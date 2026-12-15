//! A single, read-only stream for the desktop and its detached HUD.
use crate::{
    cards::Card,
    runner::{self, Challenge, Job},
    Res,
};
use eframe::egui::{Context, ViewportId};
use serde_json::{json, Value};
use std::{
    io::{BufRead, BufReader, Read, Write},
    path::Path,
    process::Stdio,
    sync::{
        mpsc::{self, Receiver, RecvTimeoutError, TryRecvError},
        Arc, Mutex,
    },
    time::{Duration, Instant},
};

const EXPIRE: Duration = Duration::from_secs(5);
const RESTART: Duration = Duration::from_secs(10);
const MAX_LINE: u64 = 8 * 1024 * 1024;
pub const HUD_ID: &str = "pukey-live-hud";

pub struct Advice {
    pub pid: u32,
    pub frame: Value,
    pub hud: Value,
}

#[derive(Clone)]
pub enum View {
    Idle(Arc<str>),
    Live(Arc<Advice>),
}

struct Latest {
    view: View,
    received: Instant,
    closed: bool,
}

impl Latest {
    fn read(&self, now: Instant) -> View {
        if self.closed || now.duration_since(self.received) >= EXPIRE {
            View::Idle("等待实时局面更新".into())
        } else {
            self.view.clone()
        }
    }

    fn update(&mut self, mut item: Value, now: Instant) -> Res<()> {
        if self.closed || item["ok"] != true {
            return Err("实时建议引擎未就绪".into());
        }
        self.view = if let Some(idle) = item["idle"].as_str() {
            View::Idle(idle.into())
        } else {
            let pid = item["pid"]
                .as_u64()
                .and_then(|v| u32::try_from(v).ok())
                .filter(|p| *p != 0)
                .ok_or("未确认实时游戏进程")?;
            if item["heartbeat"] == true {
                match self.read(now) {
                    View::Live(a) if a.pid == pid => View::Live(a),
                    _ => return Err("实时建议已过期".into()),
                }
            } else {
                let frame = &item["frame"];
                if frame["observer"] != true
                    || frame["source"] != "live"
                    || !frame["state"].is_object()
                    || frame.get("cheat").is_some()
                    || frame["state"].get("cheat").is_some()
                    || !frame["decision"].is_object()
                    || !item["hud"]["message"].is_string()
                {
                    return Err("实时建议格式不符".into());
                }
                View::Live(Arc::new(Advice {
                    pid,
                    frame: item["frame"].take(),
                    hud: item["hud"].take(),
                }))
            }
        };
        self.received = now;
        Ok(())
    }
}

// One latest value, even when the main window isn't being repainted.
#[derive(Clone)]
pub struct Shared(Arc<Mutex<Latest>>);

impl Shared {
    pub fn view(&self) -> View {
        self.0.lock().unwrap().read(Instant::now())
    }
}

pub struct Watch {
    pub shared: Shared,
    stop: mpsc::Sender<()>,
}

impl Drop for Watch {
    fn drop(&mut self) {
        self.shared.0.lock().unwrap().closed = true;
        let _ = self.stop.send(());
    }
}

fn wake(ctx: &Context) {
    ctx.request_repaint_of(ViewportId::ROOT);
    ctx.request_repaint_of(ViewportId::from_hash_of(HUD_ID));
}

impl Watch {
    pub fn start(data: &Path, ctx: &Context) -> Self {
        let shared = Shared(Arc::new(Mutex::new(Latest {
            view: View::Idle("正在读取实时局面…".into()),
            received: Instant::now(),
            closed: false,
        })));
        let (stop, cancel) = mpsc::channel();
        let (dir, ctx, feed) = (data.to_owned(), ctx.clone(), shared.clone());
        std::thread::spawn(move || {
            let mut retry = 1;
            while cancel.try_recv() == Err(TryRecvError::Empty) {
                let started = Instant::now();
                if stream(&dir, &ctx, &feed, &cancel).is_ok() {
                    break;
                }
                if started.elapsed() > RESTART {
                    retry = 1;
                }
                {
                    let mut latest = feed.0.lock().unwrap();
                    if latest.closed {
                        break;
                    }
                    latest.view = View::Idle("实时建议暂不可用，正在重新连接…".into());
                    latest.received = Instant::now();
                }
                wake(&ctx);
                if cancel.recv_timeout(Duration::from_secs(retry)) != Err(RecvTimeoutError::Timeout)
                {
                    break;
                }
                retry = (retry * 2).min(16);
            }
        });
        Self { shared, stop }
    }
}

fn stream(data: &Path, ctx: &Context, shared: &Shared, cancel: &Receiver<()>) -> Res<()> {
    let root = Challenge::directory(data)?;
    let mut child = runner::worker("watch", &root)?
        .stderr(Stdio::null())
        .spawn()?;
    let _job = Job::attach(&child)?;
    let mut pipe = child.stdin.take().ok_or("实时建议输入管道不可用")?;
    let mut output = BufReader::new(child.stdout.take().ok_or("实时建议输出管道不可用")?);
    serde_json::to_writer(&mut pipe, &json!({"card":Card::builtin().strategy}))?;
    pipe.write_all(b"\n")?;
    pipe.flush()?;
    // A blocked read cannot prevent cancellation or the watchdog from closing
    // the job. The private queue cannot publish into a later session.
    let (tx, rows) = mpsc::sync_channel(2);
    std::thread::spawn(move || {
        let mut row = Vec::new();
        loop {
            row.clear();
            if output
                .by_ref()
                .take(MAX_LINE)
                .read_until(b'\n', &mut row)
                .is_err()
                || !row.ends_with(b"\n")
            {
                break;
            }
            let Ok(item) = serde_json::from_slice::<Value>(&row) else {
                break;
            };
            if tx.send(item).is_err() {
                break;
            }
        }
    });
    let mut last = Instant::now();
    loop {
        if cancel.try_recv() != Err(TryRecvError::Empty) {
            return Ok(());
        }
        match rows.recv_timeout(Duration::from_millis(120)) {
            Ok(item) => {
                last = Instant::now();
                shared.0.lock().unwrap().update(item, last)?;
                wake(ctx);
            }
            Err(RecvTimeoutError::Timeout) if last.elapsed() < RESTART => {}
            _ => return Err("实时建议连接中断".into()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Value {
        json!({"ok":true,"pid":37,
            "frame":{"observer":true,"source":"live","state":{"round":2},
                     "decision":{"title":"选左杯"},"options":[]},
            "hud":{"round":2,"turn":3,"message":"选左杯"}})
    }
    fn latest(now: Instant) -> Latest {
        let mut state = Latest {
            view: View::Idle("pending".into()),
            received: now,
            closed: false,
        };
        state.update(sample(), now).unwrap();
        state
    }
    #[test]
    fn heartbeat_preserves_only_a_fresh_matching_frame() {
        let t = Instant::now();
        let mut state = latest(t);
        let View::Live(original) = state.read(t) else {
            panic!()
        };
        assert_eq!(original.frame["decision"]["title"], original.hud["message"]);
        let heartbeat = json!({"ok":true,"pid":37,"heartbeat":true});
        state
            .update(heartbeat.clone(), t + Duration::from_secs(3))
            .unwrap();
        let View::Live(advice) = state.read(t + Duration::from_secs(6)) else {
            panic!()
        };
        assert!(Arc::ptr_eq(&original, &advice));
        let stale = t + Duration::from_secs(8);
        assert!(matches!(state.read(stale), View::Idle(_)));
        assert!(state.update(heartbeat, stale).is_err());
        assert!(latest(t)
            .update(json!({"ok":true,"pid":38,"heartbeat":true}), t)
            .is_err());
    }
    #[test]
    fn idle_and_dropped_watcher_invalidate_detached_hud() {
        let t = Instant::now();
        let mut state = latest(t);
        state
            .update(json!({"ok":true,"idle":"等待进入对局"}), t)
            .unwrap();
        assert!(matches!(state.read(t),View::Idle(s) if &*s=="等待进入对局"));
        state.update(sample(), t).unwrap();
        let shared = Shared(Arc::new(Mutex::new(state)));
        let (stop, cancel) = mpsc::channel();
        drop(Watch {
            shared: shared.clone(),
            stop,
        });
        assert!(cancel.try_recv().is_ok());
        assert!(matches!(shared.view(), View::Idle(_)));
        assert!(shared.0.lock().unwrap().update(sample(), t).is_err());
    }
    #[test]
    fn accepts_only_live_observer_messages() {
        let t = Instant::now();
        for (key, value) in [
            ("source", json!("replay")),
            ("observer", json!(false)),
            ("decision", Value::Null),
            ("state", json!({"cheat":true})),
        ] {
            let mut item = sample();
            item["frame"][key] = value;
            assert!(latest(t).update(item, t).is_err());
        }
        for pid in [json!(0), json!(-1), json!("37"), Value::Null] {
            let mut item = sample();
            item["pid"] = pid;
            assert!(latest(t).update(item, t).is_err());
        }
    }
}
