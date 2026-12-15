#![windows_subsystem = "windows"]
mod cards;
mod decision;
mod hud;
mod panel;
mod runner;
mod tavern;
mod ui;
mod watch;
use serde_json::json;
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
};
use windows_sys::Win32::{Foundation::*, System::Threading::CreateMutexW};
type Res<T> = Result<T, Box<dyn std::error::Error + Send + Sync>>;

fn atomic(path: &Path, v: &impl serde::Serialize) -> Res<()> {
    let tmp = path.with_extension("tmp");
    let mut file = fs::File::create(&tmp)?;
    serde_json::to_writer_pretty(&mut file, v)?;
    file.flush()?;
    file.sync_all()?;
    drop(file);
    fs::rename(tmp, path)?;
    Ok(())
}

fn self_test(dir: &Path) -> Res<()> {
    let root = runner::create_batch(dir)?;
    let c = cards::Card::builtin();
    runner::verify(&root, &c)?;
    let example = cards::Card::import(
        &std::env::current_exe()?
            .parent()
            .unwrap()
            .join("cards/attack-reserve.example.json"),
        0,
    )?;
    runner::verify(&root, &example)?;
    if example.select(&json!({"lives":1}))?.params.carry_weight != 25.
        || example.select(&json!({"lives":2}))?.id != c.strategy.id
    {
        return Err("强攻分支校验失败".into());
    }
    let mut slot = cards::Slot::load(&root, 0)?;
    slot.replace(&root, 0, None)?;
    slot.replace(&root, 0, Some(c.clone()))?;
    for (i, key) in cards::KEYS.iter().enumerate() {
        let file = std::env::current_exe()?
            .parent()
            .unwrap()
            .join("cards")
            .join(format!("{key}.json"));
        let card = cards::Card::import(&file, i)?;
        runner::verify(&root, &card)?;
        let mut place = cards::Slot::load(&root, i)?;
        place.replace(&root, i, Some(card.clone()))?;
        if cards::Slot::load(&root, i)?.active.unwrap().digest() != card.digest() {
            return Err("插槽读写校验失败".into());
        }
    }
    let r = runner::invoke("demo", &root, &json!({"card":c.strategy}))?;
    if r["demo"] != true || r["outcome"] != "win" {
        return Err("演示未通过".into());
    }
    for name in [
        ".artifacts/battle/real1a/events.jsonl",
        ".artifacts/battle/real1a/timing.jsonl",
        ".artifacts/battle/real1a/event.json",
        ".local/battles/index.sqlite",
        "reports/timing-1.json",
        "examples/fair-battle-1.jsonl",
    ] {
        if fs::metadata(root.join("demo").join(name))?.len() == 0 {
            return Err(name.into());
        }
    }
    atomic(
        &root.join("self-test.json"),
        &json!({"verified_slots":3,"demo":r}),
    )
}
fn data_dir(exe: &Path) -> Res<PathBuf> {
    use std::os::windows::fs::MetadataExt;
    use windows_sys::Win32::Storage::FileSystem::FILE_ATTRIBUTE_REPARSE_POINT;
    let root = exe.parent().ok_or("无法定位程序目录")?.join("data");
    for dir in [&root, &root.join("slots"), &root.join("runs")] {
        let prepare = || -> std::io::Result<()> {
            if !dir.try_exists()? {
                fs::create_dir(dir)?;
            }
            let meta = fs::symlink_metadata(dir)?;
            if !meta.is_dir() || meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
                return Err(std::io::Error::other(
                    "需要普通目录，不能使用文件或目录链接",
                ));
            }
            let probe = dir.join(format!(
                ".write-{}-{}",
                std::process::id(),
                chrono::Utc::now().timestamp_micros()
            ));
            fs::File::create_new(&probe)?;
            fs::remove_file(probe)
        };
        prepare().map_err(|e| format!("无法写入 {}。请选择可写的安装目录。{e}", dir.display()))?;
    }
    let marker = root.join(".pukey-desk-v1");
    if !marker.try_exists()? {
        fs::File::create_new(marker)?;
    }
    Ok(root)
}

fn start() -> Res<()> {
    let args: Vec<_> = std::env::args_os().collect();
    let (challenge, panel) = panel::launch_options(&args[1..])?;
    if args.len() == 3 && args[1] == "--self-test" {
        return self_test(Path::new(&args[2]));
    }
    let preview = (args.len() == 3 + usize::from(panel) && args[1] == "--preview")
        .then(|| std::path::PathBuf::from(&args[2]));
    let mutex: Vec<u16> = if preview.is_some() {
        r"Local\PukeyDesk-Preview"
    } else {
        r"Local\PukeyDesk-0_1-Windows"
    }
    .encode_utf16()
    .chain([0])
    .collect();
    unsafe {
        if CreateMutexW(std::ptr::null(), 0, mutex.as_ptr()).is_null() {
            return Err(std::io::Error::last_os_error().into());
        }
        if GetLastError() == ERROR_ALREADY_EXISTS {
            return Err("Pukey Desk 已在运行，请打开现有窗口。".into());
        }
    }
    if args.len() == 2 && args[1] == "--self-test" {
        return self_test(&data_dir(&std::env::current_exe()?)?.join("self-test"));
    }
    let root = if let Some(p) = &preview {
        p.with_extension("preview-data")
    } else {
        data_dir(&std::env::current_exe()?)?
    };
    fs::create_dir_all(root.join("slots"))?;
    fs::create_dir_all(root.join("runs"))?;
    ui::launch(root, preview, challenge, panel)
}
fn main() {
    if let Err(e) = start() {
        let args: Vec<_> = std::env::args_os().collect();
        if args.len() == 2 && args[1] == "--self-test" {
            eprintln!("{e}");
        } else if (args.len() == 3 && (args[1] == "--self-test" || args[1] == "--preview"))
            || (args.len() == 4 && args[1] == "--preview" && args[3] == "--panel")
        {
            let _ = fs::write(
                Path::new(&args[2]).with_extension("error.txt"),
                e.to_string(),
            );
        } else {
            rfd::MessageDialog::new()
                .set_title("Pukey Desk")
                .set_description(e.to_string())
                .show();
        }
        std::process::exit(1)
    }
}
