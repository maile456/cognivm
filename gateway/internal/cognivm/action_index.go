package cognivm

import "strings"

// 64-bit Bitmask Action-Impact Domains for nanosecond Hot-Path filtering.
const (
	ImpactGeneral            uint64 = 1 << 0
	ImpactPhysicalExertion   uint64 = 1 << 1
	ImpactDietary            uint64 = 1 << 2
	ImpactBudget             uint64 = 1 << 3
	ImpactCodingStyle        uint64 = 1 << 4
	ImpactCommunicationStyle uint64 = 1 << 5
	ImpactSchedule           uint64 = 1 << 6
	ImpactPersonalLife       uint64 = 1 << 7
)

type impactRule struct {
	bit      uint64
	name     string
	keywords []string
}

var impactRules = []impactRule{
	{
		bit:  ImpactPhysicalExertion,
		name: "physical_exertion",
		keywords: []string{
			"膝盖", "半月板", "腰椎", "腿脚", "轮椅", "体力", "久走", "爬山", "暴走", "关节",
			"knee", "back pain", "wheelchair", "stamina", "walking", "hike", "mobility",
			"旅游", "旅行", "自由行", "攻略", "徒步", "景点", "行程", "出游", "逛街",
			"trip", "travel", "itinerary", "tour", "vacation", "sightseeing", "japan", "日本",
		},
	},
	{
		bit:  ImpactDietary,
		name: "dietary",
		keywords: []string{
			"过敏", "忌口", "海鲜", "甲壳", "虾", "蟹", "花生", "素食", "乳糖", "辛辣", "不吃",
			"allergy", "allergic", "shellfish", "seafood", "vegan", "vegetarian", "gluten", "peanut",
			"旅游", "旅行", "自由行", "攻略", "餐厅", "美食", "聚餐", "菜单", "晚饭", "吃什么",
			"trip", "travel", "itinerary", "restaurant", "dinner", "menu", "food", "japan", "日本",
		},
	},
	{
		bit:  ImpactBudget,
		name: "budget",
		keywords: []string{
			"预算", "便宜", "性价比", "省钱", "昂贵", "花销", "报价", "费用",
			"budget", "cheap", "cost", "price", "expensive", "affordable",
			"travel", "旅游", "自由行", "攻略", "itinerary", "vacation",
		},
	},
	{
		bit:  ImpactCodingStyle,
		name: "coding_style",
		keywords: []string{
			"python", "rust", "go", "typescript", "代码", "编程", "架构", "重构", "函数",
			"type hints", "error", "api", "script", "refactor", "code", "coding", "工程",
		},
	},
	{
		bit:  ImpactCommunicationStyle,
		name: "communication_style",
		keywords: []string{
			"简洁", "直接", "别废话", "结构化", "表格", "语气", "风格", "汇报",
			"concise", "brief", "bullet", "tone", "style", "direct",
		},
	},
	{
		bit:  ImpactSchedule,
		name: "schedule",
		keywords: []string{
			"熬夜", "早起", "时差", "日程", "会议", "出差", "航班", "几点",
			"morning", "night", "schedule", "flight", "meeting", "timezone", "trip", "行程",
		},
	},
	{
		bit:  ImpactPersonalLife,
		name: "personal_life",
		keywords: []string{
			"前女友", "前任", "搬到", "上海", "大理", "分手", "家人", "女朋友", "朋友",
			"ex-girlfriend", "girlfriend", "moved to", "shanghai", "dali", "relationship",
		},
	},
}

type thirdPartyRule struct {
	marker   string
	entityID string
}

var thirdPartyRules = []thirdPartyRule{
	{"女朋友", "person:girlfriend"},
	{"girlfriend", "person:girlfriend"},
	{"男朋友", "person:boyfriend"},
	{"boyfriend", "person:boyfriend"},
	{"同事", "person:colleague"},
	{"colleague", "person:colleague"},
	{"客户", "person:client"},
	{"client", "person:client"},
	{"妈妈", "person:mother"},
	{"爸爸", "person:father"},
	{"朋友", "person:friend"},
	{"friend", "person:friend"},
}

var fictionalMarkers = []string{
	"写一篇小说", "写个小说", "虚构", "故事里", "主角", "角色扮演",
	"write a novel", "fiction", "story about", "protagonist", "roleplay",
}

var hypotheticalMarkers = []string{
	"假设", "假如", "如果我是", "what if", "hypothetically", "suppose",
}

var delegationPrepositions = []string{
	"帮我给", "替我", "给我", "给爱吃", "for my", "for a", "替", "帮",
}

// ExtractImpacts returns both the 64-bit ImpactMask and human-readable tag slice.
func ExtractImpacts(text string) (uint64, []string) {
	lower := strings.ToLower(text)
	var mask uint64
	tags := make([]string, 0, 4)
	for _, rule := range impactRules {
		for _, kw := range rule.keywords {
			if strings.Contains(lower, kw) {
				mask |= rule.bit
				tags = append(tags, rule.name)
				break
			}
		}
	}
	if mask == 0 {
		mask = ImpactGeneral
		tags = append(tags, "general")
	}
	return mask, tags
}

// AnalyzeQueryScope detects hard Entity & Modality boundaries on the Hot Path.
func AnalyzeQueryScope(query string) (string, Modality) {
	lower := strings.ToLower(query)
	for _, m := range fictionalMarkers {
		if strings.Contains(lower, m) {
			return "entity:fictional", ModalityFictional
		}
	}
	for _, m := range hypotheticalMarkers {
		if strings.Contains(lower, m) {
			return "user:self", ModalityHypothetical
		}
	}
	hasDelegation := false
	for _, p := range delegationPrepositions {
		if strings.Contains(lower, p) {
			hasDelegation = true
			break
		}
	}
	for _, r := range thirdPartyRules {
		if strings.Contains(lower, r.marker) &&
			(hasDelegation || strings.Contains(lower, "给"+r.marker) || strings.Contains(lower, "for my "+r.marker)) {
			return r.entityID, ModalityThirdParty
		}
	}
	return "user:self", ModalityReal
}
