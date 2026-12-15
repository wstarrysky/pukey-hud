//! One independent panel job per desktop session. No game or driver input.
use crate::runner::{self, Challenge, Job};
use crate::Res;
use eframe::egui::{Context, OpenUrl};
use serde_json::Value;
use std::{
    ffi::OsString,
    io::{self, BufRead, BufReader, Read, Write},
    path::Path,
    process::Stdio,
    sync::mpsc::{self, Receiver, RecvTimeoutError, Sender},
    time::Duration,
};

pub fn launch_options(args: &[OsString]) -> Res<(Option<Challenge>, bool)> {
    let panel = args.last().is_some_and(|a| a == "--panel");
    let stripped = if panel { &args[..args.len() - 1] } else { args };
    let challenge = Challenge::parse(stripped)?;
    if panel
        && !stripped.is_empty()
        && challenge.is_none()
        && !(stripped.len() == 2 && stripped[0] == "--preview")
    {
        return Err("请使用 --panel 或 --challenge <进程号> <场次> <起点> --panel".into());
    }
    Ok((challenge, panel))
}

fn handshake(output: &mut impl BufRead) -> Res<u16> {
    let mut line = String::new();
    output.take(8192).read_line(&mut line)?;
    if !line.ends_with('\n') {
        return Err("面板引擎没有返回完整的启动结果".into());
    }
    let ready: Value = serde_json::from_str(&line)?;
    if ready["ok"] != true {
        return Err(ready["error"]
            .as_str()
            .unwrap_or("面板引擎启动失败")
            .to_owned()
            .into());
    }
    ready["port"]
        .as_u64()
        .and_then(|n| u16::try_from(n).ok())
        .filter(|n| *n != 0)
        .ok_or_else(|| "面板引擎返回无效端口".into())
}

type Event = Result<u16, String>;

fn serve(data: &Path, reopen: Receiver<()>, events: &Sender<Event>) -> Res<()> {
    let root = Challenge::directory(data)?;
    let mut child = runner::worker("panel", &root)?
        .stderr(Stdio::null())
        .spawn()?;
    let _job = Job::attach(&child)?;
    let mut input = child.stdin.take().ok_or("无法连接面板引擎")?;
    let mut output = BufReader::new(child.stdout.take().ok_or("无法读取面板引擎")?);
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let _ = tx.send(handshake(&mut output).map_err(|e| e.to_string()));
        let _ = io::copy(&mut output, &mut io::sink());
    });
    input.write_all(b"{}\n")?;
    input.flush()?;
    let port = rx
        .recv_timeout(Duration::from_secs(25))
        .map_err(|_| "等待面板启动超时或进程已退出")??;
    let mut open = true;
    loop {
        if let Some(status) = child.try_wait()? {
            return Err(format!("面板引擎已退出（{status}）").into());
        }
        if open && events.send(Ok(port)).is_err() {
            break;
        }
        open = match reopen.recv_timeout(Duration::from_millis(350)) {
            Ok(()) => true,
            Err(RecvTimeoutError::Timeout) => false,
            Err(RecvTimeoutError::Disconnected) => break,
        };
    }
    // EOF tells the server to shut down. The job also closes on process exit.
    drop(input);
    Ok(())
}

struct Service {
    reopen: Sender<()>,
    events: Receiver<Event>,
}
impl Service {
    fn start(root: &Path) -> Self {
        let data = root.to_owned();
        let (reopen, commands) = mpsc::channel();
        let (tx, events) = mpsc::channel();
        std::thread::spawn(move || {
            if let Err(e) = serve(&data, commands, &tx) {
                let _ = tx.send(Err(e.to_string()));
            }
        });
        Self { reopen, events }
    }
}

pub struct Controller {
    service: Option<Service>,
    requested: bool,
    opening: bool,
    error: Option<String>,
}
impl Controller {
    pub fn new(requested: bool) -> Self {
        Self {
            service: None,
            requested,
            opening: false,
            error: None,
        }
    }
    pub fn request(&mut self) {
        if !self.opening {
            self.requested = true;
        }
    }
    pub fn caption(&self) -> &'static str {
        if self.opening {
            "打开中…"
        } else {
            "完整看板 ↗"
        }
    }
    pub fn error(&self) -> Option<&str> {
        self.error.as_deref()
    }
    pub fn tick(&mut self, ctx: &Context, root: &Path, closing: bool) {
        if closing || ctx.input(|i| i.viewport().close_requested()) {
            return;
        }
        if std::mem::take(&mut self.requested) {
            self.error = None;
            self.opening = true;
            if !self
                .service
                .as_ref()
                .is_some_and(|w| w.reopen.send(()).is_ok())
            {
                self.service = Some(Service::start(root));
            }
        }
        let Some(worker) = &self.service else {
            return;
        };
        ctx.request_repaint_after(Duration::from_millis(if self.opening { 80 } else { 500 }));
        let event = match worker.events.try_recv() {
            Ok(event) => event,
            Err(mpsc::TryRecvError::Empty) => return,
            Err(mpsc::TryRecvError::Disconnected) => Err("面板进程已断开".into()),
        };
        self.opening = false;
        match event {
            Ok(port) => ctx.open_url(OpenUrl::new_tab(format!("http://127.0.0.1:{port}/"))),
            Err(reason) => {
                self.service = None;
                self.error = Some(format!("决策面板暂不可用，点击可重试。{reason}"));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ui_reuses_the_same_service_and_detaches_after_error() {
        let ctx = Context::default();
        let (reopen, clicks) = mpsc::channel();
        let (tx, events) = mpsc::channel();
        let mut controller = Controller::new(false);
        controller.service = Some(Service { reopen, events });
        for _ in 0..2 {
            controller.request();
            tx.send(Ok(23456)).unwrap();
            let frame = ctx.run(Default::default(), |ctx| {
                controller.tick(ctx, Path::new(""), false);
            });
            assert_eq!(clicks.try_recv(), Ok(()));
            assert!(frame.platform_output.commands.iter().any(|c| matches!(
                c, eframe::egui::OutputCommand::OpenUrl(u)
                if u.new_tab && u.url == "http://127.0.0.1:23456/"
            )));
        }
        tx.send(Err("启动失败".into())).unwrap();
        let _ = ctx.run(Default::default(), |ctx| {
            controller.tick(ctx, Path::new(""), false)
        });
        assert!(controller.service.is_none());
        assert!(controller.error().unwrap().contains("启动失败"));
        assert!(clicks.recv().is_err());
    }
    #[test]
    fn accepts_only_local_numeric_port() {
        assert_eq!(
            handshake(&mut &b"{\"ok\":true,\"port\":12345}\r\nlog\n"[..]).unwrap(),
            12345
        );
        for line in [
            "",
            "{}",
            r#"{"ok":false,"port":1234}"#,
            r#"{"ok":true,"port":0}"#,
            r#"{"ok":true,"port":65536}"#,
            r#"{"ok":true,"port":"http://example.org"}"#,
        ] {
            assert!(handshake(&mut format!("{line}\n").as_bytes()).is_err());
        }
    }
    #[test]
    fn startup_flags_are_independent() {
        let parse =
            |args: &[&str]| launch_options(&args.iter().map(OsString::from).collect::<Vec<_>>());
        assert!(matches!(parse(&[]), Ok((None, false))));
        assert!(matches!(parse(&["--panel"]), Ok((None, true))));
        assert!(matches!(
            parse(&["--preview", "native.png", "--panel"]),
            Ok((None, true))
        ));
        assert!(matches!(
            parse(&["--challenge", "42", "6", "offer", "--panel"]),
            Ok((Some(_), true))
        ));
        assert!(matches!(
            parse(&["--challenge", "42", "6", "offer"]),
            Ok((Some(_), false))
        ));
        assert!(parse(&["--challenge", "42", "6", "--panel"]).is_err());
    }
}
