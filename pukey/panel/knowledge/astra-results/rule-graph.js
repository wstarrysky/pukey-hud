window.PUKEY_GRAPH = {
  "directed": true,
  "multigraph": true,
  "graph": {
    "version": 2,
    "aliases": {
      "card:1": "查验",
      "card:2": "双杯双饮",
      "card:3": "冷静",
      "card:4": "恶魔的祝福",
      "card:5": "错乱之钟",
      "card:6": "碎杯破局",
      "card:7": "兴奋剂",
      "card:8": "天堂地狱",
      "card:9": "呕吐之吻",
      "card:10": "重置一饮",
      "card:101": "恶魔之肝 Lv.1",
      "card:102": "恶魔之肝",
      "card:103": "未核被动 ID103",
      "card:201": "烂醉 Lv.1",
      "rule:1": "规则 1",
      "rule:2": "三倍酒",
      "rule:3": "规则 3",
      "rule:4": "规则 4",
      "rule:6": "阿斯塔龙舌兰",
      "rule:7": "规则 7",
      "rule:8": "殊死一搏",
      "rule:9": "脑雾",
      "rule:10": "规则 10",
      "rule:11": "末日决战",
      "rule:12": "封印",
      "rule:13": "反转",
      "rule:14": "终杯宣告",
      "rule:15": "宿醉",
      "rule:17": "规则 17",
      "rule:19": "诡计税",
      "action:accept": "接受",
      "action:mulligan": "更换",
      "action:use": "使用卡牌",
      "action:pick": "选杯",
      "action:discard": "弃牌",
      "action:discard_ok": "确认弃牌",
      "action:flip": "确认抛币",
      "action:target": "指定目标",
      "action:pause": "保命暂停",
      "phase:DrawCard": "抽牌阶段",
      "phase:SelectTrickCard": "出牌阶段",
      "phase:PlayDrinkToBoard": "酒单阶段",
      "phase:SelectGlassPlayer": "选杯阶段",
      "phase:SuggestChangeRules": "报价阶段",
      "phase:Cheer": "碰杯",
      "phase:SelectedGlassBoth": "双方已选",
      "phase:BustPlayer": "我方出局",
      "phase:BustBartender": "对手出局",
      "phase:BustBoth": "平局直接重赛",
      "field:budget": "换规则额度",
      "field:coins": "现金",
      "field:paid": "本轮已付",
      "field:reroll_cost": "更换费用",
      "field:suggestion": "候选规则",
      "field:partner": "候选规则",
      "field:rules": "生效规则",
      "field:player": "醉意",
      "field:player_max": "上限",
      "field:opponent": "对手余量",
      "field:opponent_max": "对手余量",
      "field:lives": "蜡烛",
      "field:hand": "手牌",
      "field:selectable": "出牌资格",
      "field:sealed": "封印",
      "field:required": "基础门槛",
      "field:base_required": "基础门槛",
      "field:enabled": "出牌资格",
      "field:deck": "公开酒单",
      "field:drinks": "公开酒单",
      "field:cups": "公开位置",
      "field:known": "公开位置",
      "field:alcohol": "公开位置",
      "field:multiplier": "祝福的当前倍率",
      "field:transformed": "杯位变化",
      "field:phase": "阶段约束",
      "field:phases": "阶段约束",
      "field:targeting": "指定目标",
      "field:forced": "选杯",
      "field:discard": "弃牌",
      "field:marked": "弃牌",
      "field:reset_used": "重置一饮",
      "field:stimulant_used": "兴奋剂",
      "field:gauge": "规则进度条",
      "field:player_bust": "我方出局",
      "field:opponent_bust": "对手出局",
      "field:goal": "关卡目标",
      "field:kiss_used": "呕吐之吻",
      "phase:play": "出牌阶段",
      "phase:pick": "选杯阶段",
      "phase:offer": "酒单阶段",
      "phase:rules": "报价阶段",
      "phase:target": "指定目标",
      "phase:discard": "抽牌阶段",
      "phase:settlement": "碰杯",
      "action:offer": "换酒",
      "恶魔谕令": "反转",
      "限制": "封印",
      "三倍": "三倍酒",
      "额外明杯": "查验的第二杯",
      "钟等级": "钟的实际等级",
      "双饮": "双杯双饮",
      "祝福": "恶魔的祝福",
      "梵的祝福": "规则 17",
      "规则4": "规则 4",
      "投币速度": "投币旋转速度",
      "恶魔之肝 Lv.2": "恶魔之肝",
      "规则1": "规则 1",
      "规则2": "三倍酒",
      "规则3": "规则 3",
      "规则6": "阿斯塔龙舌兰",
      "规则7": "规则 7",
      "规则8": "殊死一搏",
      "规则9": "脑雾",
      "规则10": "规则 10",
      "规则11": "末日决战",
      "规则12": "封印",
      "规则13": "反转",
      "规则14": "终杯宣告",
      "规则15": "宿醉",
      "规则17": "规则 17",
      "规则19": "诡计税",
      "rule:11+13": "组合 11+13",
      "rule:11+19": "组合 11+19",
      "rule:12+14": "组合 12+14",
      "rule:14+19": "组合 14+19",
      "rule:2+12": "组合 2+12",
      "rule:2+13": "组合 2+13",
      "rule:9+14": "组合 9+14",
      "查验Lv1": "查验 1 阶",
      "查验Lv2": "查验 2 阶",
      "查验Lv3": "查验 3 阶",
      "查验Lv4": "查验 4 阶",
      "双杯双饮Lv1": "双杯双饮 1 阶",
      "双杯双饮Lv2": "双杯双饮 2 阶",
      "双杯双饮Lv3": "双杯双饮 3 阶",
      "双杯双饮Lv4": "双杯双饮 4 阶",
      "冷静Lv1": "冷静 1 阶",
      "冷静Lv2": "冷静 2 阶",
      "冷静Lv3": "冷静 3 阶",
      "冷静Lv4": "冷静 4 阶",
      "恶魔的祝福Lv1": "恶魔的祝福 1 阶",
      "恶魔的祝福Lv2": "恶魔的祝福 2 阶",
      "恶魔的祝福Lv3": "恶魔的祝福 3 阶",
      "恶魔的祝福Lv4": "恶魔的祝福 4 阶",
      "错乱之钟Lv1": "错乱之钟 1 阶",
      "错乱之钟Lv2": "错乱之钟 2 阶",
      "错乱之钟Lv3": "错乱之钟 3 阶",
      "天堂地狱Lv1": "天堂地狱 1 阶",
      "天堂地狱Lv2": "天堂地狱 2 阶",
      "天堂地狱Lv3": "天堂地狱 3 阶"
    },
    "sampleTurns": 911
  },
  "nodes": [
    {
      "id": "查验",
      "group": "卡牌",
      "card_id": 1,
      "passive": false,
      "base": 1
    },
    {
      "id": "双杯双饮",
      "group": "卡牌",
      "card_id": 2,
      "passive": false,
      "base": 2
    },
    {
      "id": "冷静",
      "group": "卡牌",
      "card_id": 3,
      "passive": false,
      "base": 2
    },
    {
      "id": "恶魔的祝福",
      "group": "卡牌",
      "card_id": 4,
      "passive": false,
      "base": 10
    },
    {
      "id": "错乱之钟",
      "group": "卡牌",
      "card_id": 5,
      "passive": false,
      "base": 10
    },
    {
      "id": "碎杯破局",
      "group": "卡牌",
      "card_id": 6,
      "passive": false,
      "base": 2
    },
    {
      "id": "兴奋剂",
      "group": "卡牌",
      "card_id": 7,
      "passive": false,
      "base": 1
    },
    {
      "id": "天堂地狱",
      "group": "卡牌",
      "card_id": 8,
      "passive": false,
      "base": 2
    },
    {
      "id": "呕吐之吻",
      "group": "卡牌",
      "card_id": 9,
      "passive": false
    },
    {
      "id": "重置一饮",
      "group": "卡牌",
      "card_id": 10,
      "passive": false,
      "base": 2
    },
    {
      "id": "恶魔之肝 Lv.1",
      "group": "卡牌",
      "card_id": 101,
      "passive": true
    },
    {
      "id": "恶魔之肝",
      "group": "卡牌",
      "card_id": 102,
      "passive": true
    },
    {
      "id": "未核被动 ID103",
      "group": "卡牌",
      "card_id": 103,
      "passive": true
    },
    {
      "id": "烂醉 Lv.1",
      "group": "卡牌",
      "card_id": 201,
      "passive": true
    },
    {
      "id": "规则 1",
      "group": "规则",
      "rule_id": 1
    },
    {
      "id": "三倍酒",
      "group": "规则",
      "rule_id": 2
    },
    {
      "id": "规则 3",
      "group": "规则",
      "rule_id": 3
    },
    {
      "id": "规则 4",
      "group": "规则",
      "rule_id": 4
    },
    {
      "id": "阿斯塔龙舌兰",
      "group": "规则",
      "rule_id": 6
    },
    {
      "id": "规则 7",
      "group": "规则",
      "rule_id": 7
    },
    {
      "id": "殊死一搏",
      "group": "规则",
      "rule_id": 8
    },
    {
      "id": "脑雾",
      "group": "规则",
      "rule_id": 9
    },
    {
      "id": "规则 10",
      "group": "规则",
      "rule_id": 10
    },
    {
      "id": "末日决战",
      "group": "规则",
      "rule_id": 11
    },
    {
      "id": "封印",
      "group": "规则",
      "rule_id": 12
    },
    {
      "id": "反转",
      "group": "规则",
      "rule_id": 13
    },
    {
      "id": "终杯宣告",
      "group": "规则",
      "rule_id": 14
    },
    {
      "id": "宿醉",
      "group": "规则",
      "rule_id": 15
    },
    {
      "id": "规则 17",
      "group": "规则",
      "rule_id": 17
    },
    {
      "id": "诡计税",
      "group": "规则",
      "rule_id": 19
    },
    {
      "id": "接受",
      "group": "动作"
    },
    {
      "id": "更换",
      "group": "动作"
    },
    {
      "id": "使用卡牌",
      "group": "动作"
    },
    {
      "id": "选杯",
      "group": "动作"
    },
    {
      "id": "弃牌",
      "group": "动作"
    },
    {
      "id": "确认弃牌",
      "group": "动作"
    },
    {
      "id": "确认抛币",
      "group": "动作"
    },
    {
      "id": "指定目标",
      "group": "动作"
    },
    {
      "id": "保命暂停",
      "group": "动作"
    },
    {
      "id": "抽牌阶段",
      "group": "阶段"
    },
    {
      "id": "出牌阶段",
      "group": "阶段"
    },
    {
      "id": "酒单阶段",
      "group": "阶段"
    },
    {
      "id": "选杯阶段",
      "group": "阶段"
    },
    {
      "id": "报价阶段",
      "group": "阶段"
    },
    {
      "id": "碰杯",
      "group": "阶段"
    },
    {
      "id": "双方已选",
      "group": "阶段"
    },
    {
      "id": "我方出局",
      "group": "阶段"
    },
    {
      "id": "对手出局",
      "group": "阶段"
    },
    {
      "id": "平局直接重赛",
      "group": "阶段"
    },
    {
      "id": "换酒",
      "group": "动作"
    },
    {
      "id": "换规则额度",
      "group": "资源"
    },
    {
      "id": "现金",
      "group": "资源"
    },
    {
      "id": "更换费用",
      "group": "资源"
    },
    {
      "id": "蜡烛",
      "group": "资源"
    },
    {
      "id": "储备牌估值",
      "group": "资源"
    },
    {
      "id": "本轮已付",
      "group": "资源"
    },
    {
      "id": "候选规则",
      "group": "状态"
    },
    {
      "id": "生效规则",
      "group": "状态"
    },
    {
      "id": "醉意",
      "group": "状态"
    },
    {
      "id": "上限",
      "group": "状态"
    },
    {
      "id": "对手余量",
      "group": "状态"
    },
    {
      "id": "手牌",
      "group": "状态"
    },
    {
      "id": "出牌资格",
      "group": "状态"
    },
    {
      "id": "基础门槛",
      "group": "状态"
    },
    {
      "id": "公开酒单",
      "group": "状态"
    },
    {
      "id": "公开位置",
      "group": "状态"
    },
    {
      "id": "祝福的当前倍率",
      "group": "状态"
    },
    {
      "id": "杯位变化",
      "group": "状态"
    },
    {
      "id": "阶段约束",
      "group": "状态"
    },
    {
      "id": "规则进度条",
      "group": "状态"
    },
    {
      "id": "关卡目标",
      "group": "状态"
    },
    {
      "id": "上限余量",
      "group": "状态"
    },
    {
      "id": "牌效等级",
      "group": "状态"
    },
    {
      "id": "查验的第二杯",
      "group": "状态"
    },
    {
      "id": "双饮减半概率",
      "group": "状态"
    },
    {
      "id": "冷静的分级代价",
      "group": "状态"
    },
    {
      "id": "钟的实际等级",
      "group": "状态"
    },
    {
      "id": "投币旋转速度",
      "group": "状态"
    },
    {
      "id": "出局判定",
      "group": "状态"
    },
    {
      "id": "效果未知",
      "group": "状态"
    },
    {
      "id": "手牌容量",
      "group": "状态"
    },
    {
      "id": "补牌",
      "group": "状态"
    },
    {
      "id": "双饮结算",
      "group": "状态"
    },
    {
      "id": "挑战模式",
      "group": "状态"
    },
    {
      "id": "组合 11+13",
      "group": "双规则"
    },
    {
      "id": "组合 11+19",
      "group": "双规则"
    },
    {
      "id": "组合 12+14",
      "group": "双规则"
    },
    {
      "id": "组合 14+19",
      "group": "双规则"
    },
    {
      "id": "组合 2+12",
      "group": "双规则"
    },
    {
      "id": "组合 2+13",
      "group": "双规则"
    },
    {
      "id": "组合 9+14",
      "group": "双规则"
    },
    {
      "id": "查验 1 阶",
      "group": "牌效"
    },
    {
      "id": "查验 2 阶",
      "group": "牌效"
    },
    {
      "id": "查验 3 阶",
      "group": "牌效"
    },
    {
      "id": "查验 4 阶",
      "group": "牌效"
    },
    {
      "id": "双杯双饮 1 阶",
      "group": "牌效"
    },
    {
      "id": "双杯双饮 2 阶",
      "group": "牌效"
    },
    {
      "id": "双杯双饮 3 阶",
      "group": "牌效"
    },
    {
      "id": "双杯双饮 4 阶",
      "group": "牌效"
    },
    {
      "id": "冷静 1 阶",
      "group": "牌效"
    },
    {
      "id": "冷静 2 阶",
      "group": "牌效"
    },
    {
      "id": "冷静 3 阶",
      "group": "牌效"
    },
    {
      "id": "冷静 4 阶",
      "group": "牌效"
    },
    {
      "id": "恶魔的祝福 1 阶",
      "group": "牌效"
    },
    {
      "id": "恶魔的祝福 2 阶",
      "group": "牌效"
    },
    {
      "id": "恶魔的祝福 3 阶",
      "group": "牌效"
    },
    {
      "id": "恶魔的祝福 4 阶",
      "group": "牌效"
    },
    {
      "id": "错乱之钟 1 阶",
      "group": "牌效"
    },
    {
      "id": "错乱之钟 2 阶",
      "group": "牌效"
    },
    {
      "id": "错乱之钟 3 阶",
      "group": "牌效"
    },
    {
      "id": "天堂地狱 1 阶",
      "group": "牌效"
    },
    {
      "id": "天堂地狱 2 阶",
      "group": "牌效"
    },
    {
      "id": "天堂地狱 3 阶",
      "group": "牌效"
    }
  ],
  "links": [
    {
      "source": "查验",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 1,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "查验",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 847,
      "unit": "回合"
    },
    {
      "source": "双杯双饮",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "双杯双饮",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 580,
      "unit": "回合"
    },
    {
      "source": "冷静",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "冷静",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 586,
      "unit": "回合"
    },
    {
      "source": "恶魔的祝福",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 10,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "恶魔的祝福",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 119,
      "unit": "回合"
    },
    {
      "source": "错乱之钟",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 10,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "错乱之钟",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 434,
      "unit": "回合"
    },
    {
      "source": "碎杯破局",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "碎杯破局",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 104,
      "unit": "回合"
    },
    {
      "source": "兴奋剂",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 1,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "兴奋剂",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 112,
      "unit": "回合"
    },
    {
      "source": "天堂地狱",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "天堂地狱",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 310,
      "unit": "回合"
    },
    {
      "source": "手牌",
      "target": "呕吐之吻",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 12,
      "unit": "回合"
    },
    {
      "source": "重置一饮",
      "target": "基础门槛",
      "relation": "起始醉意要求",
      "note": "使用前还需核对解锁条件、封印与当前规则。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "手牌",
      "target": "重置一饮",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 169,
      "unit": "回合"
    },
    {
      "source": "手牌",
      "target": "恶魔之肝 Lv.1",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 36,
      "unit": "回合"
    },
    {
      "source": "手牌",
      "target": "恶魔之肝",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 25,
      "unit": "回合"
    },
    {
      "source": "手牌",
      "target": "未核被动 ID103",
      "relation": "持有回合",
      "note": "同一回合可见多张同名牌时只计算一次。",
      "status": "实测",
      "weight": 5,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "三倍酒",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 40,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "三倍酒",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 53,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "规则 7",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 9,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "规则 7",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 20,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "殊死一搏",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 21,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "殊死一搏",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 20,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "脑雾",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 37,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "脑雾",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 37,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "末日决战",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 56,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "末日决战",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 58,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "封印",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 60,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "封印",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 59,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "反转",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 46,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "反转",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 67,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "终杯宣告",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 94,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "终杯宣告",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 93,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "诡计税",
      "relation": "生效回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 73,
      "unit": "回合"
    },
    {
      "source": "候选规则",
      "target": "诡计税",
      "relation": "报价回合",
      "note": "按回合计数。规则报价和实际生效分别统计。",
      "status": "实测",
      "weight": 71,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "接受",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 910,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "更换",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 364,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "使用卡牌",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 660,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "选杯",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 876,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "弃牌",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 50,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "确认弃牌",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 43,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "确认抛币",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 143,
      "unit": "回合"
    },
    {
      "source": "阶段约束",
      "target": "指定目标",
      "relation": "动作出现回合",
      "note": "同一回合重复请求只计一次，不代表已完成。",
      "status": "实测",
      "weight": 623,
      "unit": "回合"
    },
    {
      "source": "生效规则",
      "target": "组合 11+13",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 4,
      "unit": "回合"
    },
    {
      "source": "组合 11+13",
      "target": "末日决战",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 11+13",
      "target": "反转",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "生效规则",
      "target": "组合 11+19",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 23,
      "unit": "回合"
    },
    {
      "source": "组合 11+19",
      "target": "末日决战",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 11+19",
      "target": "诡计税",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "生效规则",
      "target": "组合 12+14",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 20,
      "unit": "回合"
    },
    {
      "source": "组合 12+14",
      "target": "封印",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 12+14",
      "target": "终杯宣告",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "生效规则",
      "target": "组合 14+19",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 27,
      "unit": "回合"
    },
    {
      "source": "组合 14+19",
      "target": "终杯宣告",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 14+19",
      "target": "诡计税",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "生效规则",
      "target": "组合 2+12",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 16,
      "unit": "回合"
    },
    {
      "source": "组合 2+12",
      "target": "三倍酒",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 2+12",
      "target": "封印",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "生效规则",
      "target": "组合 2+13",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 5,
      "unit": "回合"
    },
    {
      "source": "组合 2+13",
      "target": "三倍酒",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 2+13",
      "target": "反转",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "生效规则",
      "target": "组合 9+14",
      "relation": "组合生效",
      "note": "两种规则同时生效的回合总数。",
      "status": "实测",
      "weight": 22,
      "unit": "回合"
    },
    {
      "source": "组合 9+14",
      "target": "脑雾",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "组合 9+14",
      "target": "终杯宣告",
      "relation": "组成规则",
      "note": "同时核对两种规则对当前行动的约束。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "查验",
      "target": "查验 1 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 1,
      "unit": "度"
    },
    {
      "source": "查验 1 阶",
      "target": "查验的第二杯",
      "relation": "额外辨认一杯的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0,
      "unit": "比例"
    },
    {
      "source": "查验",
      "target": "查验 2 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 13,
      "unit": "度"
    },
    {
      "source": "查验 2 阶",
      "target": "查验的第二杯",
      "relation": "额外辨认一杯的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.3,
      "unit": "比例"
    },
    {
      "source": "查验",
      "target": "查验 3 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 25,
      "unit": "度"
    },
    {
      "source": "查验 3 阶",
      "target": "查验的第二杯",
      "relation": "额外辨认一杯的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.6,
      "unit": "比例"
    },
    {
      "source": "查验",
      "target": "查验 4 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 37,
      "unit": "度"
    },
    {
      "source": "查验 4 阶",
      "target": "查验的第二杯",
      "relation": "额外辨认一杯的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.9,
      "unit": "比例"
    },
    {
      "source": "双杯双饮",
      "target": "双杯双饮 1 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "双杯双饮 1 阶",
      "target": "双饮减半概率",
      "relation": "醉意增量减半的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0,
      "unit": "比例"
    },
    {
      "source": "双杯双饮",
      "target": "双杯双饮 2 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 14,
      "unit": "度"
    },
    {
      "source": "双杯双饮 2 阶",
      "target": "双饮减半概率",
      "relation": "醉意增量减半的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.1,
      "unit": "比例"
    },
    {
      "source": "双杯双饮",
      "target": "双杯双饮 3 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 26,
      "unit": "度"
    },
    {
      "source": "双杯双饮 3 阶",
      "target": "双饮减半概率",
      "relation": "醉意增量减半的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.25,
      "unit": "比例"
    },
    {
      "source": "双杯双饮",
      "target": "双杯双饮 4 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 38,
      "unit": "度"
    },
    {
      "source": "双杯双饮 4 阶",
      "target": "双饮减半概率",
      "relation": "醉意增量减半的概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.5,
      "unit": "比例"
    },
    {
      "source": "冷静",
      "target": "冷静 1 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "冷静 1 阶",
      "target": "冷静的分级代价",
      "relation": "上限损失",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 3,
      "unit": "度"
    },
    {
      "source": "冷静 1 阶",
      "target": "醉意",
      "relation": "降低醉意",
      "note": "最低降至零。",
      "status": "牌面",
      "weight": 8,
      "unit": "度"
    },
    {
      "source": "冷静",
      "target": "冷静 2 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 14,
      "unit": "度"
    },
    {
      "source": "冷静 2 阶",
      "target": "冷静的分级代价",
      "relation": "上限损失",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "冷静 2 阶",
      "target": "醉意",
      "relation": "降低醉意",
      "note": "最低降至零。",
      "status": "牌面",
      "weight": 8,
      "unit": "度"
    },
    {
      "source": "冷静",
      "target": "冷静 3 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 26,
      "unit": "度"
    },
    {
      "source": "冷静 3 阶",
      "target": "冷静的分级代价",
      "relation": "上限损失",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 1,
      "unit": "度"
    },
    {
      "source": "冷静 3 阶",
      "target": "醉意",
      "relation": "降低醉意",
      "note": "最低降至零。",
      "status": "牌面",
      "weight": 8,
      "unit": "度"
    },
    {
      "source": "冷静",
      "target": "冷静 4 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 38,
      "unit": "度"
    },
    {
      "source": "冷静 4 阶",
      "target": "冷静的分级代价",
      "relation": "上限损失",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 1,
      "unit": "度"
    },
    {
      "source": "冷静 4 阶",
      "target": "醉意",
      "relation": "降低醉意",
      "note": "最低降至零。",
      "status": "牌面",
      "weight": 10,
      "unit": "度"
    },
    {
      "source": "恶魔的祝福",
      "target": "恶魔的祝福 1 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 10,
      "unit": "度"
    },
    {
      "source": "恶魔的祝福 1 阶",
      "target": "祝福的当前倍率",
      "relation": "对指定明杯的倍率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 2,
      "unit": "倍"
    },
    {
      "source": "恶魔的祝福",
      "target": "恶魔的祝福 2 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 22,
      "unit": "度"
    },
    {
      "source": "恶魔的祝福 2 阶",
      "target": "祝福的当前倍率",
      "relation": "对指定明杯的倍率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 3,
      "unit": "倍"
    },
    {
      "source": "恶魔的祝福",
      "target": "恶魔的祝福 3 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 34,
      "unit": "度"
    },
    {
      "source": "恶魔的祝福 3 阶",
      "target": "祝福的当前倍率",
      "relation": "对指定明杯的倍率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 4,
      "unit": "倍"
    },
    {
      "source": "恶魔的祝福",
      "target": "恶魔的祝福 4 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 46,
      "unit": "度"
    },
    {
      "source": "恶魔的祝福 4 阶",
      "target": "祝福的当前倍率",
      "relation": "对指定明杯的倍率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 5,
      "unit": "倍"
    },
    {
      "source": "错乱之钟",
      "target": "错乱之钟 1 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 10,
      "unit": "度"
    },
    {
      "source": "错乱之钟 1 阶",
      "target": "钟的实际等级",
      "relation": "按失败率折算的成功概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.5,
      "unit": "比例"
    },
    {
      "source": "错乱之钟",
      "target": "错乱之钟 2 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 22,
      "unit": "度"
    },
    {
      "source": "错乱之钟 2 阶",
      "target": "钟的实际等级",
      "relation": "按失败率折算的成功概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.7,
      "unit": "比例"
    },
    {
      "source": "错乱之钟",
      "target": "错乱之钟 3 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 34,
      "unit": "度"
    },
    {
      "source": "错乱之钟 3 阶",
      "target": "钟的实际等级",
      "relation": "按失败率折算的成功概率",
      "note": "仅适用于该等级。",
      "status": "牌面",
      "weight": 0.9,
      "unit": "比例"
    },
    {
      "source": "天堂地狱",
      "target": "天堂地狱 1 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 2,
      "unit": "度"
    },
    {
      "source": "天堂地狱 1 阶",
      "target": "投币旋转速度",
      "relation": "相对初始转速",
      "note": "转速不代表结果概率。",
      "status": "牌面",
      "weight": 1,
      "unit": "比例"
    },
    {
      "source": "天堂地狱",
      "target": "天堂地狱 2 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 14,
      "unit": "度"
    },
    {
      "source": "天堂地狱 2 阶",
      "target": "投币旋转速度",
      "relation": "相对初始转速",
      "note": "转速不代表结果概率。",
      "status": "牌面",
      "weight": 0.5,
      "unit": "比例"
    },
    {
      "source": "天堂地狱",
      "target": "天堂地狱 3 阶",
      "relation": "醉意要求",
      "note": "已解锁时按当前醉意核对，另计脑雾影响。",
      "status": "牌面",
      "weight": 26,
      "unit": "度"
    },
    {
      "source": "天堂地狱 3 阶",
      "target": "投币旋转速度",
      "relation": "相对初始转速",
      "note": "转速不代表结果概率。",
      "status": "牌面",
      "weight": 0.25,
      "unit": "比例"
    },
    {
      "source": "醉意",
      "target": "上限余量",
      "relation": "占用容量",
      "note": "当前上限扣除醉意就是剩余空间。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "上限",
      "target": "上限余量",
      "relation": "确定可用空间",
      "note": "达到上限即有出局风险，必须严格留有余量。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "上限余量",
      "target": "出局判定",
      "relation": "评估风险",
      "note": "同时复查双方终局条件及特殊规则。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "对手余量",
      "target": "出局判定",
      "relation": "判断终结机会",
      "note": "对方还需增加的醉意受终杯宣告等规则影响。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "醉意",
      "target": "出牌资格",
      "relation": "核对有效门槛",
      "note": "醉意下降后应重新检查后续组合能否继续。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "基础门槛",
      "target": "出牌资格",
      "relation": "核对要求",
      "note": "结合规则、解锁和手牌状态确定可用性。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "牌效等级",
      "target": "醉意",
      "relation": "决定当前效果",
      "note": "同名牌的可用等级受已解锁等级与出牌时醉意共同限制。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "冷静",
      "target": "上限",
      "relation": "以容量换取空间",
      "note": "使用时同时降低醉意和上限。",
      "status": "牌面",
      "weight": null,
      "unit": ""
    },
    {
      "source": "冷静",
      "target": "出牌资格",
      "relation": "可能跌破门槛",
      "note": "先核对准备接着使用的牌。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "冷静",
      "target": "储备牌估值",
      "relation": "救急代价",
      "note": "优先比较能避开风险又不损失上限的路线。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "查验",
      "target": "公开位置",
      "relation": "揭示杯值",
      "note": "即使能由酒单推算数值，未翻明的杯仍可能不能被指定。",
      "status": "牌面",
      "weight": null,
      "unit": ""
    },
    {
      "source": "查验",
      "target": "指定目标",
      "relation": "选择暗杯",
      "note": "只有仍未明示的目标才需要查验。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "查验",
      "target": "双杯双饮",
      "relation": "定位后分配",
      "note": "可先查明高杯，再考虑取其余两杯。",
      "status": "推演",
      "weight": null,
      "unit": ""
    },
    {
      "source": "双杯双饮",
      "target": "选杯",
      "relation": "选择两杯",
      "note": "分别核对两个目标，再按总量评估自己余量。",
      "status": "牌面",
      "weight": null,
      "unit": ""
    },
    {
      "source": "双杯双饮",
      "target": "双饮结算",
      "relation": "合并估算",
      "note": "保命时不能预支概率减半收益。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "双饮结算",
      "target": "双饮减半概率",
      "relation": "结算次序",
      "note": "遇到减伤和负杯时的精确处理顺序尚待核实。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "双饮结算",
      "target": "补牌",
      "relation": "观察补牌",
      "note": "补牌张数可能变化，不按固定张数承诺后续牌力。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "恶魔的祝福",
      "target": "公开位置",
      "relation": "只选明杯",
      "note": "必须已经揭示目标位置。",
      "status": "牌面",
      "weight": null,
      "unit": ""
    },
    {
      "source": "恶魔的祝福",
      "target": "双杯双饮",
      "relation": "放大并留杯",
      "note": "将放大后的杯留给对手前，应确认两杯合计仍安全。",
      "status": "推演",
      "weight": null,
      "unit": ""
    },
    {
      "source": "错乱之钟",
      "target": "选杯",
      "relation": "影响对方饮酒",
      "note": "成功时对手喝剩余两杯，失败时仍可只喝一杯。",
      "status": "牌面",
      "weight": null,
      "unit": ""
    },
    {
      "source": "错乱之钟",
      "target": "规则进度条",
      "relation": "可能加快进度",
      "note": "对手实际饮杯数与进度变化相关。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "碎杯破局",
      "target": "指定目标",
      "relation": "选择要移除的杯",
      "note": "移除后应重新核对剩余杯位。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "碎杯破局",
      "target": "补牌",
      "relation": "补牌条件",
      "note": "无法保证碎杯后一定补牌。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "兴奋剂",
      "target": "恶魔之肝 Lv.1",
      "relation": "后续获得被动",
      "note": "当前选杯不提前计算用药后才获得的减伤。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "兴奋剂",
      "target": "恶魔之肝",
      "relation": "持续效果",
      "note": "需按当前手牌中实际存在的被动计算。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "恶魔之肝",
      "target": "未核被动 ID103",
      "relation": "减伤范围",
      "note": "等级和多张叠加效果仍需核实。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "天堂地狱",
      "target": "确认抛币",
      "relation": "先确定目标",
      "note": "选择原杯位后才确认抛币。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "确认抛币",
      "target": "杯位变化",
      "relation": "读回新杯值",
      "note": "观察到负三度和九度两类结果。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "杯位变化",
      "target": "公开位置",
      "relation": "更新位置",
      "note": "优先使用变换后的明杯数值。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "呕吐之吻",
      "target": "上限",
      "relation": "靠近上限时核对门槛",
      "note": "读取当前牌面要求，不固定为某一醉意。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "呕吐之吻",
      "target": "手牌",
      "relation": "余牌可能清空",
      "note": "区分当轮结束与后续继续时的手牌状态。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "重置一饮",
      "target": "手牌",
      "relation": "消耗后重抽",
      "note": "新手牌可能打散已有组合，不能预先指定抽牌结果。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "重置一饮",
      "target": "封印",
      "relation": "换牌后的限制",
      "note": "原放行牌种能否保留仍待验证。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 1",
      "target": "公开酒单",
      "relation": "双倍酒",
      "note": "比较二度和十度杯对双方的影响。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "三倍酒",
      "target": "公开酒单",
      "relation": "放大酒度",
      "note": "三度和十五度杯需要分别核对安全余量。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 3",
      "target": "公开酒单",
      "relation": "可出现水",
      "note": "更换后负杯可能使对方远离上限。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 4",
      "target": "公开酒单",
      "relation": "可出现九度杯",
      "note": "不能假定每份新酒单都含低度杯。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "阿斯塔龙舌兰",
      "target": "对手余量",
      "relation": "重新评估对方醉意",
      "note": "留意对手醉意降低和高度杯出现。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 7",
      "target": "手牌",
      "relation": "可发生换牌",
      "note": "手牌张数相同时也应重新读取牌种。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 7",
      "target": "效果未知",
      "relation": "重抽范围",
      "note": "被动牌是否参与重抽仍需验证。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "殊死一搏",
      "target": "上限余量",
      "relation": "防范高度杯",
      "note": "留足最差情况下的安全余量。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "脑雾",
      "target": "基础门槛",
      "relation": "提高要求",
      "note": "按基础门槛增加二十度计算，已调整的要求不重复加算。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "封印",
      "target": "出牌资格",
      "relation": "限制主动牌",
      "note": "只考虑当前未被封印且达到要求的牌。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 10",
      "target": "效果未知",
      "relation": "规则尚待核对",
      "note": "仅凭编号不能确认实际效果。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "末日决战",
      "target": "公开酒单",
      "relation": "正负杯并存",
      "note": "留意水的降醉作用及与反转的组合。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "反转",
      "target": "对手余量",
      "relation": "改变对手增量方向",
      "note": "正酒会降低对方醉意，负杯可能增加对方醉意。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "终杯宣告",
      "target": "出局判定",
      "relation": "需要额外超限",
      "note": "模型要求对方超过上限至少十度才直接取胜。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "宿醉",
      "target": "烂醉 Lv.1",
      "relation": "手牌可能被替换",
      "note": "替换后的牌可能改变当前可选路线。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "烂醉 Lv.1",
      "target": "醉意",
      "relation": "被动影响",
      "note": "需重新评估本轮饮酒后醉意。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 17",
      "target": "上限",
      "relation": "可能降低上限",
      "note": "比较双方饮酒量时须考虑额外损失。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则 17",
      "target": "效果未知",
      "relation": "同度与减伤",
      "note": "双方同度时的比较及与被动效果的先后顺序尚待核实。",
      "status": "待证",
      "weight": null,
      "unit": ""
    },
    {
      "source": "诡计税",
      "target": "现金",
      "relation": "出牌成本",
      "note": "模型按每次使用主动牌扣一百枚估算。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "现金",
      "target": "更换费用",
      "relation": "核对余额",
      "note": "可用现金与允许支出的额度分别核对。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "换规则额度",
      "target": "更换费用",
      "relation": "限制总支出",
      "note": "留足后续风险规则的处理空间。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "本轮已付",
      "target": "更换",
      "relation": "限制重复支付",
      "note": "同一轮已付过费用时，不重复做付费决定。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "更换",
      "target": "候选规则",
      "relation": "重新报价",
      "note": "更换后可能得到同样的规则。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "更换",
      "target": "换酒",
      "relation": "按阶段区分",
      "note": "换酒和换规则使用各自当前显示的报价。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "换酒",
      "target": "公开酒单",
      "relation": "重新评估",
      "note": "新酒单可能与原酒单相同，费用按公开余额单独核对。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "接受",
      "target": "生效规则",
      "relation": "确认规则",
      "note": "报价仅表示候选，应按确认后公开的规则评估。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "报价阶段",
      "target": "候选规则",
      "relation": "读取报价",
      "note": "提案和费用齐备后才能作出选择。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "酒单阶段",
      "target": "公开酒单",
      "relation": "核对酒种",
      "note": "酒单说明有哪些酒，尚未翻开的杯位需要另行判断。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "出牌阶段",
      "target": "使用卡牌",
      "relation": "选择动作",
      "note": "比较出牌与直接选杯。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "使用卡牌",
      "target": "出牌资格",
      "relation": "核对可用性",
      "note": "不能只依赖界面的可选标记。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "选杯阶段",
      "target": "选杯",
      "relation": "核对目标",
      "note": "确认前需验证目标杯与当前焦点一致。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "抽牌阶段",
      "target": "弃牌",
      "relation": "超出容量时选择",
      "note": "先看需要弃几张，再评估留下的组合。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "手牌容量",
      "target": "确认弃牌",
      "relation": "核对张数",
      "note": "标记足量后才确认弃牌。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "弃牌",
      "target": "储备牌估值",
      "relation": "比较留牌",
      "note": "兼顾查验、分配与救急能力。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "双方已选",
      "target": "碰杯",
      "relation": "等待结算",
      "note": "进入结算后不再追加选杯。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "碰杯",
      "target": "出局判定",
      "relation": "观察双方结果",
      "note": "等待结算状态稳定。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "出局判定",
      "target": "我方出局",
      "relation": "判定损失",
      "note": "核对对手是否同时达到出局条件。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "出局判定",
      "target": "对手出局",
      "relation": "判定取胜",
      "note": "核对自身是否仍然安全。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "出局判定",
      "target": "平局直接重赛",
      "relation": "双方出局",
      "note": "重新核对上限和手牌，不预设重置。",
      "status": "实测",
      "weight": null,
      "unit": ""
    },
    {
      "source": "规则进度条",
      "target": "报价阶段",
      "relation": "提示规则时机",
      "note": "进度信息不能用来预知具体规则。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "挑战模式",
      "target": "关卡目标",
      "relation": "选择评估方向",
      "note": "连续挑战还要考虑上限的长期损失。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "挑战模式",
      "target": "蜡烛",
      "relation": "核对备用机会",
      "note": "剩余机会较少时应特别谨慎。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    },
    {
      "source": "蜡烛",
      "target": "保命暂停",
      "relation": "风险复核",
      "note": "没有充分把握时保留人工复核机会。",
      "status": "引擎",
      "weight": null,
      "unit": ""
    }
  ]
};
