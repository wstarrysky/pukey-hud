use crate::{atomic, Res};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{fs, io::Read, path::Path};

pub const KEYS: [&str; 3] = ["attack", "balanced", "economy"];
pub const NAMES: [&str; 3] = ["强进攻", "综合", "经济"];
const LIMIT: usize = 128 * 1024;
const BUILTIN: &str = include_str!("../../artifacts/strategy/attack-redraw-v4.json");

#[derive(Clone, Serialize, Deserialize, Debug)]
#[serde(deny_unknown_fields)]
pub struct Pack {
    pub schema: u8,
    pub id: String,
    pub params: Params,
    pub evidence: serde_json::Map<String, Value>,
}
#[derive(Clone, Serialize, Deserialize, Debug)]
#[serde(deny_unknown_fields)]
pub struct Params {
    pub match_weight: f64,
    pub low_probability: f64,
    pub control: f64,
    pub carry_floor: u8,
    pub carry_weight: f64,
    pub rescue_calm: bool,
    #[serde(default)]
    pub attack: bool,
    #[serde(default)]
    pub hold_setup: bool,
    #[serde(default)]
    pub chain_reserve: bool,
    #[serde(default)]
    pub protect_combo: bool,
}
#[derive(Clone, Serialize, Deserialize, Debug)]
#[serde(deny_unknown_fields)]
pub struct Rule {
    pub metric: String,
    pub at_most: u32,
    pub strategy: Pack,
}
#[derive(Clone, Serialize, Deserialize, Debug)]
#[serde(deny_unknown_fields)]
pub struct Card {
    pub schema: u8,
    pub slot: String,
    pub name: String,
    pub budget_limit: u32,
    pub strategy: Pack,
    #[serde(default)]
    pub rules: Vec<Rule>,
}
impl Card {
    pub fn parse(raw: &[u8], i: usize) -> Res<Self> {
        if raw.len() > LIMIT {
            return Err("卡片超过 128 KiB".into());
        }
        let bytes = raw.strip_prefix(&[239, 187, 191]).unwrap_or(raw);
        let card = match serde_json::from_slice::<Card>(bytes) {
            Ok(c) => c,
            Err(e) if i == 0 => {
                let strategy: Pack =
                    serde_json::from_slice(bytes).map_err(|_| format!("卡片格式错误 · {e}"))?;
                Self {
                    schema: 2,
                    slot: KEYS[0].into(),
                    name: "强攻策略".into(),
                    strategy,
                    budget_limit: 500,
                    rules: vec![],
                }
            }
            Err(e) => return Err(format!("请导入对应档位的二版卡片 · {e}").into()),
        };
        card.validate(i)?;
        Ok(card)
    }
    pub fn validate(&self, i: usize) -> Res<()> {
        if self.slot != KEYS[i] {
            return Err(format!("档位不匹配，请选择{}卡片", NAMES[i]).into());
        }
        if self.schema != 2
            || self.name.trim().is_empty()
            || self.name.chars().count() > 20
            || self.name.chars().any(char::is_control)
            || self.budget_limit > 500
            || self.rules.len() > 4
        {
            return Err("卡片版本、名称、预算或分支数量不合法".into());
        }
        let mut ids = std::collections::HashSet::new();
        for r in &self.rules {
            if !matches!(r.metric.as_str(), "lives" | "player_max" | "coins") {
                return Err("卡片分支只允许按备用生命、醉意上限或硬币判断".into());
            }
        }
        for pack in self.packs() {
            let p = &pack.params;
            if pack.schema != 1
                || pack.evidence.is_empty()
                || !ids.insert(&pack.id)
                || !p.rescue_calm
                || p.attack != (i == 0)
                || (p.attack && p.match_weight == 0.)
                || (p.hold_setup && !p.attack)
                || ((p.chain_reserve || p.protect_combo) && !p.hold_setup)
                || ![p.match_weight, p.low_probability, p.control]
                    .iter()
                    .all(|n| (0.0..=1.0).contains(n))
                || !(0.0..=50.).contains(&p.carry_weight)
                || p.carry_floor > 30
            {
                return Err("卡片策略与档位、参数范围或冷静保护不兼容".into());
            }
        }
        if serde_json::to_vec(self).unwrap().len() > LIMIT {
            return Err("规范化卡片超过 128 KiB".into());
        }
        Ok(())
    }
    pub fn packs(&self) -> impl Iterator<Item = &Pack> {
        std::iter::once(&self.strategy).chain(self.rules.iter().map(|r| &r.strategy))
    }
    pub fn select(&self, state: &Value) -> Res<&Pack> {
        for r in &self.rules {
            let n = state[&r.metric]
                .as_u64()
                .ok_or("缺少卡片分支所需的公开信息")?;
            if n <= u64::from(r.at_most) {
                return Ok(&r.strategy);
            }
        }
        Ok(&self.strategy)
    }
    pub fn digest(&self) -> String {
        format!("{:x}", Sha256::digest(serde_json::to_vec(self).unwrap()))
    }
    pub fn builtin() -> Self {
        Self {
            name: "强攻布局  V4".into(),
            ..Self::parse(BUILTIN.as_bytes(), 0).unwrap()
        }
    }
    pub fn import(file: &Path, i: usize) -> Res<Self> {
        if !file
            .extension()
            .is_some_and(|s| s.eq_ignore_ascii_case("json"))
            || file.to_string_lossy().starts_with(r"\\")
            || !file.is_file()
        {
            return Err("请选择本地 JSON 卡片".into());
        }
        let mut buf = vec![];
        fs::File::open(file)?
            .take((LIMIT + 1) as u64)
            .read_to_end(&mut buf)?;
        Self::parse(&buf, i)
    }
}

#[derive(Default, Clone, Serialize, Deserialize)]
pub struct Slot {
    pub active: Option<Card>,
    pub previous: Option<Card>,
}
impl Slot {
    pub fn load(root: &Path, i: usize) -> Res<Self> {
        let path = root.join(format!("{}.json", KEYS[i]));
        if !path.try_exists()? {
            return Ok(Self {
                active: (i == 0).then(Card::builtin),
                previous: None,
            });
        }
        let data: Value = serde_json::from_slice(&fs::read(path)?)?;
        let hash = format!("{:x}", Sha256::digest(serde_json::to_vec(&data["cards"])?));
        if data["sha256"] != hash {
            return Err("插槽内容校验失败，请重新导入卡片".into());
        }
        let slot: Self = serde_json::from_value(data["cards"].clone())?;
        for c in slot.active.iter().chain(slot.previous.iter()) {
            c.validate(i)?
        }
        Ok(slot)
    }
    pub fn replace(&mut self, root: &Path, i: usize, c: Option<Card>) -> Res<()> {
        if let Some(card) = &c {
            card.validate(i)?
        }
        if self.active.as_ref().map(Card::digest) == c.as_ref().map(Card::digest) {
            return Ok(());
        }
        let next = Self {
            active: c,
            previous: self.active.clone(),
        };
        let cards = serde_json::to_value(&next)?;
        let hash = format!("{:x}", Sha256::digest(serde_json::to_vec(&cards)?));
        atomic(
            &root.join(format!("{}.json", KEYS[i])),
            &json!({"cards":cards,"sha256":hash}),
        )?;
        *self = next;
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn boundaries() {
        let mut c = Card::builtin();
        assert!(c.validate(1).is_err());
        let mut p = c.strategy.clone();
        p.id = "rescue".into();
        c.rules.push(Rule {
            metric: "lives".into(),
            at_most: 1,
            strategy: p,
        });
        c.validate(0).unwrap();
        assert_eq!(c.select(&json!({"lives":1})).unwrap().id, "rescue");
        assert_eq!(
            c.select(&json!({"lives":2})).unwrap().id,
            "attack-redraw-v4"
        );
        assert!(c.select(&json!({})).is_err());
        c.rules[0].strategy.params.rescue_calm = false;
        assert!(c.validate(0).is_err());
        assert!(Card::parse(
            BUILTIN
                .replace("\"control\":", "\"control\":1,\"control\":")
                .as_bytes(),
            0
        )
        .is_err());
    }
    #[test]
    fn isolation() {
        let tmp = std::env::temp_dir().join(format!(
            "pukey-slots-{}-{}",
            std::process::id(),
            chrono::Utc::now().timestamp_nanos_opt().unwrap()
        ));
        fs::create_dir(&tmp).unwrap();
        let mut slot = Slot::load(&tmp, 0).unwrap();
        let old = slot.active.as_ref().unwrap().digest();
        let mut c = Card::builtin();
        c.name = "测试".into();
        slot.replace(&tmp, 0, Some(c)).unwrap();
        assert!(Slot::load(&tmp, 1).unwrap().active.is_none());
        let mut second = Slot::load(&tmp, 0).unwrap();
        second.replace(&tmp, 0, second.previous.clone()).unwrap();
        assert_eq!(Slot::load(&tmp, 0).unwrap().active.unwrap().digest(), old);
        fs::write(tmp.join("attack.json"), b"{}").unwrap();
        assert!(Slot::load(&tmp, 0).is_err());
        fs::remove_file(tmp.join("attack.json")).unwrap();
        fs::remove_dir(tmp).unwrap();
    }
}
