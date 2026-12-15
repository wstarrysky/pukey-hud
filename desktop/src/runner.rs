use crate::{
    atomic,
    cards::{Card, Pack},
    Res,
};
use chrono::Local;
use serde_json::{json, Value};
use std::{
    fs,
    io::Write,
    os::windows::{io::AsRawHandle, process::CommandExt},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::mpsc::{Receiver, RecvTimeoutError, Sender, TryRecvError},
    time::Duration,
};
use windows_sys::Win32::{
    Foundation::{CloseHandle, HANDLE},
    System::JobObjects::*,
};

pub(crate) struct Job(HANDLE);
impl Drop for Job {
    fn drop(&mut self) {
        unsafe {
            CloseHandle(self.0);
        }
    }
}
impl Job {
    pub(crate) fn attach(child: &std::process::Child) -> Res<Self> {
        // The engine blocks on stdin until it is owned by this job. Killing the UI
        // cannot leave a background driver running unattended.
        unsafe {
            let h = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if h.is_null() {
                return Err(std::io::Error::last_os_error().into());
            }
            let job = Self(h);
            let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if SetInformationJobObject(
                h,
                JobObjectExtendedLimitInformation,
                &limits as *const _ as *const std::ffi::c_void,
                std::mem::size_of_val(&limits) as u32,
            ) == 0
                || AssignProcessToJobObject(h, child.as_raw_handle()) == 0
            {
                return Err(std::io::Error::last_os_error().into());
            }
            Ok(job)
        }
    }
}
pub(crate) fn worker(cmd: &str, root: &Path) -> Res<Command> {
    let path = std::env::current_exe()?
        .parent()
        .unwrap()
        .join("PukeyEngine/PukeyEngine.exe");
    if !path.is_file() {
        return Err("缺少随包引擎，请重新安装完整程序".into());
    }
    let mut command = Command::new(&path);
    command
        .current_dir(path.parent().unwrap())
        .args([cmd])
        .arg(root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .creation_flags(0x08000000);
    Ok(command)
}

pub fn invoke(cmd: &str, root: &Path, args: &Value) -> Res<Value> {
    let mut child = worker(cmd, root)?.spawn()?;
    let _job = Job::attach(&child)?;
    let mut input = child.stdin.take().unwrap();
    serde_json::to_writer(&mut input, args)?;
    input.write_all(b"\n")?;
    drop(input);
    let output = child.wait_with_output()?;
    if !output.status.success() {
        return Err(format!(
            "引擎退出 {} · {}",
            output.status,
            String::from_utf8_lossy(&output.stderr)
                .chars()
                .take(200)
                .collect::<String>()
        )
        .into());
    }
    let status: Value = serde_json::from_slice(&output.stdout)?;
    if status["ok"] != true {
        return Err(status["error"]
            .as_str()
            .unwrap_or("引擎未返回有效结果")
            .to_owned()
            .into());
    }
    Ok(status)
}
pub fn verify(root: &Path, c: &Card) -> Res<()> {
    for p in c.packs() {
        let v = invoke("verify", root, &json!(p))?;
        if v["id"] != p.id || v["checks"].as_object().map(|m| m.len()) != Some(8) {
            return Err("未通过全部回放检查".into());
        }
    }
    Ok(())
}
pub fn create_batch(dir: &Path) -> Res<PathBuf> {
    fs::create_dir_all(dir)?;
    let path = dir.join(format!(
        "{}-{}",
        Local::now().format("%Y%m%d-%H%M%S-%3f"),
        std::process::id()
    ));
    fs::create_dir(&path)?;
    Ok(path)
}
pub enum Update {
    Info(String),
    Probe(Value),
    Resume(Challenge, bool),
    Done(String),
    Failure(String),
}

/// Only an explicit command-line request may start a challenge on launch.
pub struct Challenge {
    pub pid: u32,
    pub round: u32,
    step: String,
}

impl Challenge {
    pub fn parse(args: &[std::ffi::OsString]) -> Res<Option<Self>> {
        if args.first().is_none_or(|arg| arg != "--challenge") {
            return Ok(None);
        }
        let [_, pid, round, step] = args else {
            return Err("用法：--challenge <游戏进程号> <场次> <起点>".into());
        };
        let pid = pid.to_str().ok_or("无效的游戏进程号")?.parse::<u32>()?;
        let round = round.to_str().ok_or("无效的场次")?.parse::<u32>()?;
        let step = step.to_str().ok_or("无效的起点")?;
        Ok(Some(Self::checked(pid, round, step)?))
    }

    fn checked(pid: u32, round: u32, step: &str) -> Res<Self> {
        if pid == 0
            || !(1..=99).contains(&round)
            || !matches!(
                step,
                "wall_return" | "lobby" | "victory" | "offer" | "bar" | "continue"
            )
        {
            return Err("请核对游戏进程号、挑战场次及起点".into());
        }
        Ok(Self {
            pid,
            round,
            step: step.to_owned(),
        })
    }

    fn probe_pid(v: &Value) -> Res<u32> {
        v["pid"]
            .as_u64()
            .and_then(|n| u32::try_from(n).ok())
            .filter(|&pid| pid > 0)
            .ok_or_else(|| "恢复检查未确认游戏进程".into())
    }

    pub fn resume_probe(
        root: &Path,
        invoke_worker: impl FnOnce(&str, &Path, &Value) -> Res<Value>,
    ) -> Res<Self> {
        let v = invoke_worker("resume_probe", root, &json!({}))?;
        let pid = Self::probe_pid(&v)?;
        if v.get("waiting").is_some() && v["waiting"] != false {
            return Err("恢复检查尚未就绪".into());
        }
        let round = v["round"]
            .as_u64()
            .and_then(|n| u32::try_from(n).ok())
            .ok_or("恢复检查未确认场次")?;
        let step = v["step"].as_str().ok_or("恢复检查未确认起点")?;
        Self::checked(pid, round, step)
    }

    // Some viewport transitions surface as a worker error before the probe
    // can return a structured waiting reply. Never retry a driver command.
    fn transient_probe_error(message: &str) -> Option<&'static str> {
        match message
            .strip_prefix("助手无法完成请求。")
            .unwrap_or(message)
        {
            "没有唯一游戏视口"
            | "视口正在切换"
            | "界面挂载已变化"
            | "界面对象已替换"
            | "界面对象已失效" => Some("游戏视口正在切换，等待画面稳定"),
            "焦点正在切换"
            | "可见文字已更新"
            | "界面正在切换"
            | "界面未稳定"
            | "不能核实活动菜单" => Some("正在核对当前菜单和操作焦点"),
            "请先进入对局" => Some("等待进入挑战对局或酒吧"),
            _ => None,
        }
    }

    // The worker is read-only. Only the UI can consume a successful probe and
    // start driving. Dropping the cancellation sender also wakes the timer.
    pub fn wait_for_resume(
        root: &Path,
        was_stopped: bool,
        tx: &Sender<Update>,
        cancel: &Receiver<()>,
        mut invoke_worker: impl FnMut(&str, &Path, &Value) -> Res<Value>,
    ) -> Res<Self> {
        let mut game = None;
        Self::resume_probe(root, |cmd, path, args| loop {
            if cancel.try_recv() != Err(TryRecvError::Empty) {
                return Err("已停止等待".into());
            }
            if Self::empty_stop(root)? != was_stopped {
                return Err("停止标记已变化，未接管".into());
            }
            let reply = invoke_worker(cmd, path, args);
            if cancel.try_recv() != Err(TryRecvError::Empty) {
                return Err("已停止等待".into());
            }
            let reason = match reply {
                Ok(v) => {
                    let pid = Self::probe_pid(&v)?;
                    if *game.get_or_insert(pid) != pid {
                        return Err("游戏进程已改变，请重新恢复驾驶".into());
                    }
                    if v["waiting"] != true {
                        return Ok(v);
                    }
                    v["reason"]
                        .as_str()
                        .map(str::trim)
                        .filter(|s| !s.is_empty())
                        .ok_or("等待检查缺少原因")?
                        .to_owned()
                }
                Err(error) => Self::transient_probe_error(&error.to_string())
                    .ok_or(error)?
                    .to_owned(),
            };
            tx.send(Update::Info(reason)).map_err(|_| "已停止等待")?;
            if cancel.recv_timeout(Duration::from_millis(1500)) != Err(RecvTimeoutError::Timeout) {
                return Err("已停止等待".into());
            }
        })
    }

    // Called only by an explicit resume action. Never clear a nonempty user STOP.
    pub fn empty_stop(root: &Path) -> Res<bool> {
        use std::os::windows::fs::MetadataExt;
        use windows_sys::Win32::Storage::FileSystem::FILE_ATTRIBUTE_REPARSE_POINT;
        match fs::symlink_metadata(root.join("STOP")) {
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(false),
            Err(e) => Err(e.into()),
            Ok(m)
                if m.is_file()
                    && m.len() == 0
                    && m.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT == 0 =>
            {
                Ok(true)
            }
            _ => Err("检测到自定义 STOP，已保留。请先确认停止原因。".into()),
        }
    }

    pub fn resume_after_probe(root: &Path, was_stopped: bool) -> Res<()> {
        if was_stopped && Self::empty_stop(root)? {
            fs::remove_file(root.join("STOP"))?;
        }
        Ok(())
    }

    pub fn directory(data: &Path) -> Res<PathBuf> {
        use std::os::windows::fs::MetadataExt;
        use windows_sys::Win32::Storage::FileSystem::FILE_ATTRIBUTE_REPARSE_POINT;
        let root = data.join("runs/fair99");
        if !root.try_exists()? {
            fs::create_dir(&root)?;
        }
        let meta = fs::symlink_metadata(&root)?;
        if !meta.is_dir() || meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0 {
            return Err("挑战记录目录不允许重定向".into());
        }
        Ok(root)
    }

    pub fn run(
        &self,
        root: &Path,
        invoke_worker: impl FnOnce(&str, &Path, &Value) -> Res<Value>,
    ) -> Res<String> {
        if root.join("STOP").try_exists()? {
            return Err("挑战目录中已有 STOP，未启动驾驶。".into());
        }
        let card = Card::builtin();
        card.validate(0)?;
        let request = json!({"pid": self.pid, "round": self.round, "step": self.step,
                            "card": card.strategy, "budget": 2400});
        let result = invoke_worker("challenge", root, &request)?;
        Ok(result["message"]
            .as_str()
            .unwrap_or("挑战驾驶已结束")
            .to_owned())
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Goal {
    #[default]
    Standard,
    Advance,
    Kiss,
    Fragment,
}

impl Goal {
    pub const ALL: [Self; 4] = [Self::Standard, Self::Advance, Self::Kiss, Self::Fragment];

    pub fn title(self) -> &'static str {
        match self {
            Self::Standard => "常规取胜",
            Self::Advance => "自动按关卡",
            Self::Kiss => "已解锁色欲 · 找呕吐之吻",
            Self::Fragment => "已拿女神碎片",
        }
    }

    pub fn available(self, state: &Value) -> bool {
        matches!(self, Self::Standard | Self::Advance) || state["level"] == 3
    }

    pub fn can_play(self, state: &Value) -> bool {
        self != Self::Fragment && self.available(state) && state["ready"] == true
    }

    pub fn can_repeat(self, state: &Value) -> bool {
        self == Self::Standard && can_loop(state)
    }

    pub fn hint(self, state: &Value) -> &'static str {
        match self {
            Self::Standard if self.can_repeat(state)=>"循环只在同关胜利后继续。失败、平局或局面变化时停止。",
            Self::Standard if state["ready"]==true=>"此处仅支持单场。手动完成探索或剧情后，可从下一场酒单接入。",
            Self::Standard=>"从首轮酒单开始。检测到可自动返场的局面后，解锁循环。",
            Self::Advance=>match state["level"].as_u64(){
                Some(1|2)=>"单场取胜。胜利后查看墙镜，确认本关钥匙是否出现。",
                Some(3) if state["next_round"].as_u64().is_some_and(|n|n<=3)=>"单场争取取回两把钥匙。胜利后请检查结算和钥匙。",
                Some(3)=>"单场尝试让对手超醉。结算后检查房门和碎片，手动探索。",
                Some(4)=>"单场取胜。结算后请查看终局选项，手动选择结局。",
                Some(5)=>"以持续作战为目标，尽量保留醉意上限。本场结算后停止。",
                _=>"检测关卡后显示对应的单场目标。结算后由你处理剧情。",
            },
            Self::Kiss=>"单场寻找并使用「呕吐之吻」，争取获胜。结算后请检查并拾取女神碎片。",
            Self::Fragment=>"仅显示指引，不会发键。确认已持有双钥匙和女神碎片后，在吧台选「想要封闭地狱」，回忆后选「吞下现实的痛苦」。",
        }
    }

    fn after_win(self, level: u64, n: u64, result: &Value) -> String {
        let hint=match (self,level) {
            (Self::Kiss,3)=>"请核对本场是否用过「呕吐之吻」，检查并拾取结算页上的女神碎片。未出现时可再查房门和手牌。".to_owned(),
            (Self::Advance,1|2)=>"请查看墙镜，确认本关钥匙是否出现。".to_owned(),
            (Self::Advance,3) if n<=3=>"请检查两把钥匙是否已取回，并留意房门与女神碎片。".to_owned(),
            (Self::Advance,3)=>{
                // Compare the public final pair only. The archive does not report story unlocks.
                let rival=&result["opponent"];
                let margin=rival[0].as_i64().zip(rival[1].as_i64())
                    .filter(|&(_,cap)|cap>0).and_then(|(after,cap)|after.checked_sub(cap));
                let prefix=match margin {
                    Some(extra) if extra>=10=>format!("对手超出上限 {extra}°，达到超醉参考值。"),
                    Some(_)=>"未达到超醉参考值。".to_owned(),
                    None=>String::new(),
                };
                format!("{prefix}请查看房门与女神碎片，手动推进剧情。")
            },
            (Self::Advance,4)=>"请查看终局选项，手动选择结局。".to_owned(),
            (Self::Advance,5)=>"持续作战请留意剩余醉意上限。".to_owned(),
            _=>String::new(),
        };
        format!("{} · 第 {n} 场获胜。{hint}", stage(&result["level"]))
    }
}

pub struct Plan {
    pub root: PathBuf,
    pub card: Card,
    pub count: u32,
    pub budget: u32,
    pub initial: Value,
    pub goal: Goal,
}
pub fn stage(level: &Value) -> String {
    match level.as_u64() {
        Some(n @ 1..=4) => format!("主线 {n}"),
        Some(5) => "挑战模式".to_owned(),
        _ => "关卡未记录".to_owned(),
    }
}
pub fn can_loop(state: &Value) -> bool {
    state["ready"] == true
        && state["loop"] == true
        && state["level"] == 3
        && state["round"].as_u64().is_some_and(|r| r >= 4)
        && state["lives"].as_u64().is_some_and(|l| l > 0)
}
fn next(
    state: &Value,
    expected_pid: u64,
    expected_level: u64,
    expected_round: u64,
    from_win: bool,
) -> Res<()> {
    if state["ready"] != true
        || state["pid"] != expected_pid
        || !(1..=5).contains(&expected_level)
        || state["level"] != expected_level
        || state["from_win"] != from_win
        || state["round"]
            .as_u64()
            .and_then(|n| n.checked_add(u64::from(from_win)))
            != Some(expected_round)
        || (from_win && !can_loop(state))
        || state["next_round"] != expected_round
        || expected_pid == 0
        || expected_round == 0
    {
        return Err("游戏进程、关卡、场次或起始画面已变化，已停止。请重新检测".into());
    }
    Ok(())
}
fn record(root: &Path, item: Value) -> Res<()> {
    let mut log = fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(root.join("results.jsonl"))?;
    writeln!(log, "{}", item)?;
    log.sync_data()?;
    Ok(())
}
impl Plan {
    pub fn run(&self, tx: &Sender<Update>) -> Res<String> {
        self.series(tx, invoke)
    }
    fn series(
        &self,
        tx: &Sender<Update>,
        mut call: impl FnMut(&str, &Path, &Value) -> Res<Value>,
    ) -> Res<String> {
        let root = &self.root;
        let pid = self.initial["pid"].as_u64().ok_or("游戏进程无效")?;
        let level = self.initial["level"].as_u64().ok_or("缺少关卡")?;
        let from_win = self.initial["from_win"]
            .as_bool()
            .ok_or("无法识别起始画面")?;
        let first = self.initial["next_round"].as_u64().ok_or("缺少起始场次")?;
        next(&self.initial, pid, level, first, from_win)?;
        if !self.goal.can_play(&self.initial) {
            return Err("此目标不允许当前关卡自动对战，请重新选择。".into());
        }
        if self.count != 1 && !self.goal.can_repeat(&self.initial) {
            return Err("当前目标或关卡仅支持单场。".into());
        }
        let budget = self.budget.min(self.card.budget_limit);
        let sha = self.card.digest();
        atomic(&root.join("card.json"), &self.card)?;
        atomic(
            &root.join("batch.json"),
            &json!({"schema":1,"version":env!("CARGO_PKG_VERSION"),"created":Local::now().to_rfc3339(),"slot":self.card.slot,"name":self.card.name,"sha256":sha,"level":level,"from_win":from_win,"first":first,"limit":self.count,"budget":budget,"goal":self.goal}),
        )?;
        let stop = root.join("STOP");
        let mut wins = 0u32;
        loop {
            if stop.try_exists()? {
                return Ok(format!("已停止 · 胜 {wins} 场"));
            }
            let n = first + u64::from(wins);
            let state = call("probe", root, &json!({}))?;
            let resume = from_win || wins > 0;
            next(&state, pid, level, n, resume)?;
            if self.count != 1 && !self.goal.can_repeat(&state) {
                return Err("当前已不满足自动返场条件，已停止。".into());
            }
            let pack: &Pack = self.card.select(&state)?;
            let _ = tx.send(Update::Info(format!(
                "{} · 第 {n} 场   ·   已胜 {wins} 场   ·   {}",
                stage(&state["level"]),
                pack.id
            )));
            if stop.try_exists()? {
                return Ok(format!("已停止 · 胜 {wins} 场"));
            }
            let result = call(
                "play",
                root,
                &json!({"pid":pid,"level":level,"round":n,"from_win":resume,"budget":budget,"card":pack,"goal":self.goal}),
            )?;
            if result["level"] != level || result["round"] != n {
                return Err("结算关卡或场号与当前批次不符，已停止".into());
            }
            record(
                root,
                json!({"time":Local::now().to_rfc3339(),"strategy":pack.id,"sha256":sha,"level":level,"round":n,"goal":self.goal,"result":result}),
            )?;
            if result["outcome"] != "win" {
                let why = match result["outcome"].as_str() {
                    Some("loss") => "本场落败",
                    Some("paused") => "本场暂停",
                    Some("draw") => "本场平局",
                    Some("stopped") => "手动停止",
                    _ => "未确认胜利",
                };
                return Ok(format!("{why} · 已胜 {wins} 场，循环结束"));
            }
            if self.goal != Goal::Standard {
                return Ok(self.goal.after_win(level, n, &result));
            }
            wins += 1;
            if self.count != 0 && wins >= self.count {
                return Ok(format!("批次完成 · {wins} 场全胜"));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn challenge_requires_explicit_verified_arguments() {
        let parse = |args: &[&str]| {
            Challenge::parse(
                &args
                    .iter()
                    .map(std::ffi::OsString::from)
                    .collect::<Vec<_>>(),
            )
        };
        assert!(parse(&[]).unwrap().is_none());
        assert!(parse(&["--preview", "file"]).unwrap().is_none());
        assert!(parse(&["--challenge"]).is_err());
        for args in [
            ["0", "6", "wall_return"],
            ["7", "0", "offer"],
            ["7", "100", "offer"],
            ["7", "6", "skip"],
        ] {
            assert!(parse(&["--challenge", args[0], args[1], args[2]]).is_err());
        }
        for step in [
            "wall_return",
            "lobby",
            "victory",
            "offer",
            "bar",
            "continue",
        ] {
            assert!(parse(&["--challenge", "7", "6", step]).unwrap().is_some());
        }
    }

    #[test]
    fn transition_error_retries_only_the_read_only_probe() {
        let root = std::env::temp_dir().join(format!("resume-absent-{}", std::process::id()));
        let (tx, updates) = std::sync::mpsc::channel();
        let (_cancel, cancelled) = std::sync::mpsc::channel();
        let mut calls = 0;
        let request = Challenge::wait_for_resume(&root, false, &tx, &cancelled, |cmd, _, _| {
            assert_eq!(cmd, "resume_probe");
            calls += 1;
            match calls {
                1 => Err("助手无法完成请求。没有唯一游戏视口".into()),
                2 => Ok(json!({"pid":7,"round":4,"step":"continue"})),
                _ => panic!("unexpected retry"),
            }
        })
        .unwrap();
        assert!(matches!(updates.try_recv(), Ok(Update::Info(s)) if s.contains("视口")));
        let mut attempts = 0;
        let result = request.run(&root, |cmd, _, _| {
            assert_eq!(cmd, "challenge");
            attempts += 1;
            Err("助手无法完成请求。没有唯一游戏视口".into())
        });
        assert!(result.is_err());
        assert_eq!((calls, attempts), (2, 1));
    }

    #[test]
    fn broken_records_and_unverified_game_do_not_retry() {
        let root = std::env::temp_dir().join(format!("resume-absent-{}", std::process::id()));
        let (tx, updates) = std::sync::mpsc::channel();
        let (_cancel, cancelled) = std::sync::mpsc::channel();
        for text in [
            "助手无法完成请求。上一段操作记录不完整",
            "助手无法完成请求。游戏版本不匹配",
            "视口挂载表不可核验",
            "界面正在切换，数据损坏",
            "游戏窗口进程变化",
        ] {
            let mut calls = 0;
            let result = Challenge::wait_for_resume(&root, false, &tx, &cancelled, |_, _, _| {
                calls += 1;
                assert_eq!(calls, 1);
                Err(text.into())
            });
            assert_eq!(result.err().unwrap().to_string(), text);
        }
        assert!(updates.try_recv().is_err());
    }

    #[test]
    fn a_transient_error_does_not_forget_the_first_game() {
        let root = std::env::temp_dir().join(format!("resume-absent-{}", std::process::id()));
        let (tx, _updates) = std::sync::mpsc::channel();
        let (_cancel, cancelled) = std::sync::mpsc::channel();
        let mut calls = 0;
        let result = Challenge::wait_for_resume(&root, false, &tx, &cancelled, |_, _, _| {
            calls += 1;
            match calls {
                1 => Ok(json!({"waiting":true,"pid":7,"reason":"正在进入酒吧"})),
                2 => Err("焦点正在切换".into()),
                3 => Ok(json!({"pid":8,"round":1,"step":"lobby"})),
                _ => panic!("changed PID"),
            }
        });
        assert!(result.err().unwrap().to_string().contains("进程已改变"));
        assert_eq!(calls, 3);
    }

    #[test]
    fn resume_rechecks_a_waiting_game_and_reports_why() {
        let root = std::env::temp_dir().join(format!("resume-absent-{}", std::process::id()));
        let (tx, updates) = std::sync::mpsc::channel();
        let (_cancel, cancelled) = std::sync::mpsc::channel();
        let mut calls = 0;
        let req = Challenge::wait_for_resume(&root, false, &tx, &cancelled, |cmd, _, args| {
            assert_eq!(cmd, "resume_probe");
            assert_eq!(args, &json!({}));
            calls += 1;
            match calls {
                1 => Ok(json!({"waiting":true,"reason":"等首轮酒单","pid":7})),
                2 => Ok(json!({"pid":7,"round":1,"step":"offer"})),
                _ => unreachable!(),
            }
        })
        .unwrap();
        assert!(matches!(updates.try_recv(), Ok(Update::Info(s)) if s.contains("等首轮酒单")));
        assert_eq!(
            (calls, req.pid, req.round, req.step.as_str()),
            (2, 7, 1, "offer")
        );
    }

    #[test]
    fn resume_rejects_switched_process_or_incomplete_wait() {
        let root = std::env::temp_dir().join(format!("resume-absent-{}", std::process::id()));
        let (tx, _updates) = std::sync::mpsc::channel();
        let (_cancel, cancelled) = std::sync::mpsc::channel();
        for v in [
            json!({"waiting":true,"pid":7}),
            json!({"waiting":true,"pid":0,"reason":"切换中"}),
        ] {
            assert!(
                Challenge::wait_for_resume(&root, false, &tx, &cancelled, |_, _, _| Ok(v.clone()))
                    .is_err()
            );
        }
        let mut calls = 0;
        let result = Challenge::wait_for_resume(&root, false, &tx, &cancelled, |_, _, _| {
            calls += 1;
            match calls {
                1 => Ok(json!({"waiting":true,"pid":7,"reason":"切换中"})),
                2 => Ok(json!({"pid":8,"round":1,"step":"lobby"})),
                _ => unreachable!(),
            }
        });
        assert!(result.is_err());
        assert_eq!(calls, 2);
    }

    #[test]
    fn cancel_during_probe_discards_ready_result() {
        let root = std::env::temp_dir().join(format!("resume-absent-{}", std::process::id()));
        let (tx, _updates) = std::sync::mpsc::channel();
        let (cancel, cancelled) = std::sync::mpsc::channel();
        let result = Challenge::wait_for_resume(&root, false, &tx, &cancelled, |_, _, _| {
            cancel.send(()).unwrap();
            Ok(json!({"pid":7,"round":1,"step":"lobby"}))
        });
        assert!(result.is_err());
        drop(cancel);
        assert!(
            Challenge::wait_for_resume(&root, false, &tx, &cancelled, |_, _, _| panic!(
                "late probe"
            ))
            .is_err()
        );
    }

    #[test]
    fn resume_validates_probe_and_preserves_new_or_custom_stop() {
        let root = std::env::temp_dir().join(format!(
            "desk-resume-{}-{}",
            std::process::id(),
            chrono::Utc::now().timestamp_micros()
        ));
        fs::create_dir(&root).unwrap();
        let stop = root.join("STOP");
        assert!(!Challenge::empty_stop(&root).unwrap());
        fs::File::create_new(&stop).unwrap();
        let user_stop = Challenge::empty_stop(&root).unwrap();
        assert!(user_stop);
        for v in [
            json!({"pid":0,"round":7,"step":"continue"}),
            json!({"pid":234,"round":100,"step":"offer"}),
            json!({"pid":234,"round":7,"step":"skip"}),
            json!({"round":7,"step":"lobby"}),
            json!({"pid":234,"round":"7","step":"victory"}),
        ] {
            assert!(Challenge::resume_probe(&root, |_, _, _| Ok(v)).is_err());
            assert!(stop.exists());
        }
        let req = Challenge::resume_probe(&root, |name, path, input| {
            assert_eq!(name, "resume_probe");
            assert_eq!(path, root);
            assert_eq!(input, &json!({}));
            Ok(json!({"pid":234,"round":7,"step":"continue"}))
        })
        .unwrap();
        assert_eq!(
            (req.pid, req.round, req.step.as_str()),
            (234, 7, "continue")
        );
        Challenge::resume_after_probe(&root, false).unwrap();
        assert!(stop.exists());
        Challenge::resume_after_probe(&root, user_stop).unwrap();
        assert!(!stop.exists());
        fs::write(&stop, b"custom").unwrap();
        assert!(Challenge::empty_stop(&root).is_err());
        assert!(Challenge::resume_after_probe(&root, true).is_err());
        assert_eq!(fs::read_to_string(&stop).unwrap(), "custom");
        fs::remove_file(stop).unwrap();
        fs::remove_dir(root).unwrap();
    }
    #[test]
    fn challenge_reuses_ledger_and_honors_stop_before_invocation() {
        let data = std::env::temp_dir().join(format!(
            "desk-fair-{}-{}",
            std::process::id(),
            chrono::Utc::now().timestamp_micros()
        ));
        fs::create_dir(&data).unwrap();
        fs::create_dir(data.join("runs")).unwrap();
        let root = Challenge::directory(&data).unwrap();
        let req = Challenge {
            pid: 7,
            round: 6,
            step: "wall_return".into(),
        };
        let ledger = root.join("challenge.jsonl");
        fs::write(&ledger, "keep").unwrap();
        assert_eq!(Challenge::directory(&data).unwrap(), root);
        let msg = req
            .run(&root, |cmd, dir, args| {
                assert_eq!(cmd, "challenge");
                assert_eq!(dir, data.join("runs/fair99"));
                assert_eq!(args["pid"], 7);
                assert_eq!(args["round"], 6);
                assert_eq!(args["step"], "wall_return");
                assert_eq!(args["card"]["id"], "attack-redraw-v4");
                assert_eq!(args["budget"], 2400);
                Ok(json!({"ok":true,"message":"已结束","won":[1,2,3,4,5]}))
            })
            .unwrap();
        assert_eq!(msg, "已结束");
        fs::write(root.join("STOP"), "manual").unwrap();
        assert!(req.run(&root, |_, _, _| panic!("STOP")).is_err());
        assert_eq!(fs::read_to_string(root.join("STOP")).unwrap(), "manual");
        assert_eq!(fs::read_to_string(&ledger).unwrap(), "keep");
        fs::remove_file(root.join("STOP")).unwrap();
        fs::remove_file(ledger).unwrap();
        fs::remove_dir(root).unwrap();
        fs::remove_dir(data.join("runs")).unwrap();
        fs::remove_dir(data).unwrap();
    }
    #[test]
    fn story_choices_never_start_a_batch_or_allow_a_stale_goal() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let state = json!({"ready":true, "pid":77, "level":3, "round":6,
            "next_round":7, "from_win":true, "loop":true, "lives":2});
        assert_eq!(Goal::default(), Goal::Standard);
        assert!(Goal::Standard.can_repeat(&state));
        assert!(Goal::Fragment.available(&state));
        assert!(!Goal::Fragment.can_play(&state));
        let root = std::env::temp_dir().join(format!("desk-locked-{}", std::process::id()));
        let mut plan = Plan {
            root: root.clone(),
            initial: state.clone(),
            count: 1,
            budget: 0,
            card: Card::builtin(),
            goal: Goal::Fragment,
        };
        for (goal, level, count) in [
            (Goal::Fragment, 3, 1),
            (Goal::Kiss, 4, 1),
            (Goal::Kiss, 3, 5),
            (Goal::Advance, 3, 0),
            (Goal::Advance, 3, 10),
        ] {
            plan.goal = goal;
            plan.count = count;
            plan.initial["level"] = json!(level);
            if level != 3 {
                plan.initial["from_win"] = json!(false);
                plan.initial["next_round"] = json!(6);
            } else {
                plan.initial = state.clone();
            }
            assert!(plan
                .series(&tx, |_, _, _| panic!("must not contact worker"))
                .is_err());
            assert!(!root.exists());
        }
        for level in [1, 2, 4, 5] {
            let other = json!({"ready":true,"level":level});
            assert!(!Goal::Kiss.available(&other));
            assert!(!Goal::Fragment.available(&other));
        }
    }

    #[test]
    fn goal_propagates_to_worker_and_archive_and_stops_after_one_match() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let parent = std::env::temp_dir().join(format!("desk-goals-{}", std::process::id()));
        for (goal, key) in [(Goal::Advance, "advance"), (Goal::Kiss, "kiss")] {
            let root = create_batch(&parent.join(key)).unwrap();
            let initial = json!({"pid":77,"level":3,"round":6,"next_round":7,
                "ready":true,"loop":true,"from_win":true,"lives":3});
            let plan = Plan {
                root: root.clone(),
                card: Card::builtin(),
                budget: 0,
                initial: initial.clone(),
                goal,
                count: 1,
            };
            let mut calls = 0;
            let info = plan
                .series(&tx, |cmd, _, args| {
                    calls += 1;
                    if cmd == "probe" {
                        return Ok(initial.clone());
                    }
                    assert_eq!(cmd, "play");
                    assert_eq!(args["goal"], key);
                    assert_eq!(args["from_win"], true);
                    Ok(json!({"round":7,"level":3,"outcome":"win","opponent":[88,78]}))
                })
                .unwrap();
            assert_eq!(calls, 2);
            assert!(info.contains("碎片") && info.contains("房门"));
            assert!(info.contains(if goal == Goal::Kiss {
                "呕吐之吻"
            } else {
                "超出上限 10°"
            }));
            for name in ["batch.json", "results.jsonl"] {
                let v: Value = serde_json::from_slice(&fs::read(root.join(name)).unwrap()).unwrap();
                assert_eq!(v["goal"], key);
                fs::remove_file(root.join(name)).unwrap();
            }
            fs::remove_file(root.join("card.json")).unwrap();
            fs::remove_dir(&root).unwrap();
            fs::remove_dir(root.parent().unwrap()).unwrap();
        }
        fs::remove_dir(parent).unwrap();
    }

    #[test]
    fn advance_hints_do_not_infer_unlocks() {
        for (level, n, part) in [
            (1, 2, "墙镜"),
            (2, 4, "墙镜"),
            (3, 3, "钥匙"),
            (3, 4, "超醉"),
            (4, 3, "终局"),
            (5, 8, "上限"),
        ] {
            let state = json!({"level":level,"next_round":n,"opponent":[87,78]});
            assert!(Goal::Advance.hint(&state).contains(part));
            let text = Goal::Advance.after_win(level, n, &state);
            assert!(text.contains(part));
            assert!(!text.contains("通关"));
            if level == 3 && n == 4 {
                assert!(text.contains("未达到"))
            }
        }
        let text = Goal::Advance.after_win(3, 8, &json!({"level":3}));
        assert!(text.contains("房门") && !text.contains("达到"));
    }
    #[test]
    fn each_opening_is_bound_to_one_stage() {
        let (tx, _rx) = std::sync::mpsc::channel();
        let parent = std::env::temp_dir().join(format!("desk-stage-{}", std::process::id()));
        for level in 1..=5 {
            let root = create_batch(&parent.join(level.to_string())).unwrap();
            let state = json!({"pid":55,"level":level,"ready":true,"round":1,"next_round":1,"loop":false,"from_win":false,"lives":0});
            let mut plan = Plan {
                root: root.clone(),
                initial: state.clone(),
                card: Card::builtin(),
                budget: 0,
                count: 0,
                goal: Goal::Standard,
            };
            assert!(plan
                .series(&tx, |_, _, _| panic!("no loop allowed"))
                .is_err());
            plan.count = 1;
            let mut calls = 0;
            plan.series(&tx, |cmd, _, request| {
                if cmd == "probe" {
                    return Ok(state.clone());
                }
                assert_eq!(cmd, "play");
                assert_eq!(request["level"], level);
                assert_eq!(request["goal"], "standard");
                assert_eq!(request["from_win"], false);
                calls += 1;
                Ok(json!({"level":level,"round":1,"outcome":"win"}))
            })
            .unwrap();
            assert_eq!(calls, 1);
            for file in ["batch.json", "results.jsonl"] {
                let v: Value = serde_json::from_slice(&fs::read(root.join(file)).unwrap()).unwrap();
                assert_eq!(v["level"], level);
            }
            assert!(plan
                .series(&tx, |cmd, _, _| if cmd == "probe" {
                    Ok(state.clone())
                } else {
                    Ok(json!({"level":0,"round":1,"outcome":"win"}))
                })
                .is_err());
            assert_eq!(
                fs::read_to_string(root.join("results.jsonl"))
                    .unwrap()
                    .lines()
                    .count(),
                1
            );
            for file in ["card.json", "batch.json", "results.jsonl"] {
                fs::remove_file(root.join(file)).unwrap();
            }
            fs::remove_dir(&root).unwrap();
            fs::remove_dir(root.parent().unwrap()).unwrap();
        }
        fs::remove_dir(parent).unwrap();
        assert_eq!(stage(&json!(5)), "挑战模式");
        assert_eq!(stage(&json!(3)), "主线 3");
        assert_eq!(stage(&Value::Null), "关卡未记录");
    }
    #[test]
    fn stop_conditions() {
        let s = json!({"ready":true,"pid":77,"level":3,"round":4,"next_round":4,"from_win":false,"loop":true,"lives":3});
        assert!(next(&s, 78, 3, 4, false).is_err());
        assert!(next(&s, 77, 3, 5, false).is_err());
        assert!(next(&s, 77, 2, 4, false).is_err());
        assert!(next(&s, 77, 3, 4, true).is_err());
        let dir = std::env::temp_dir();
        for (idx, limit) in [0, 1, 5, 10].into_iter().enumerate() {
            let root = create_batch(&dir).unwrap();
            let plan = Plan {
                root: root.clone(),
                card: Card::builtin(),
                budget: 120,
                count: limit,
                initial: s.clone(),
                goal: Goal::Standard,
            };
            let mut rounds = 0;
            let (tx, _rx) = std::sync::mpsc::channel();
            plan.series(&tx, |cmd, root, v| {
                if cmd == "probe" {
                    if rounds==0{return Ok(s.clone())}
                    return Ok(json!({"pid":77,"ready":true,"level":3,"from_win":true,"loop":true,"round":3+rounds,"next_round":4+rounds,"lives":3}));
                }
                assert_eq!(cmd, "play");
                assert_eq!(v["round"], 4 + rounds);
                assert_eq!(v["level"],3);
                assert_eq!(v["from_win"],rounds>0);
                assert_eq!(v["budget"], 120);
                rounds += 1;
                if idx == 0 {
                    fs::write(root.join("STOP"), b"")?;
                }
                Ok(json!({"level":3,"round":v["round"],"outcome":if rounds==3{"loss"}else{"win"}}))
            })
            .unwrap();
            assert_eq!(rounds, [1, 1, 3, 3][idx]);
            assert_eq!(
                fs::read_to_string(root.join("results.jsonl"))
                    .unwrap()
                    .lines()
                    .count(),
                rounds as usize
            );
            for entry in fs::read_dir(&root).unwrap() {
                fs::remove_file(entry.unwrap().path()).unwrap();
            }
            fs::remove_dir(&root).unwrap();
        }
    }
}
