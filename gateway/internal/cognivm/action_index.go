package cognivm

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
			"macos", "macbook", "windows", "powershell", "zsh", "终端", "开发机", "开发环境", "脚本",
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

// Precompiled flat byte-level DFAs and static tag lookup table for zero-alloc Hot Path.
var (
	impactDFA  *byteDFA
	scopeDFA   *byteDFA
	maskToTags [256][]string
)

const (
	scopeBitFictional    uint64 = 1 << 0
	scopeBitHypothetical uint64 = 1 << 1
	scopeBitDelegation   uint64 = 1 << 2
	// Bits 3..14 correspond to thirdPartyRules[0..11]
	scopeThirdPartyBaseShift = 3
)

func init() {
	// 1. Build Impact DFA
	var impPats []struct {
		pat string
		bit uint64
	}
	for _, r := range impactRules {
		for _, kw := range r.keywords {
			impPats = append(impPats, struct {
				pat string
				bit uint64
			}{pat: kw, bit: r.bit})
		}
	}
	impactDFA = newByteDFA(impPats)

	// Precompute all 256 combinations of impact tag slices (0 allocs at runtime!)
	maskToTags[0] = []string{"general"}
	for m := 1; m < 256; m++ {
		var t []string
		for _, r := range impactRules {
			if (uint64(m) & r.bit) != 0 {
				t = append(t, r.name)
			}
		}
		if len(t) == 0 {
			t = []string{"general"}
		}
		maskToTags[m] = t
	}

	// 2. Build Scope DFA
	var scPats []struct {
		pat string
		bit uint64
	}
	for _, m := range fictionalMarkers {
		scPats = append(scPats, struct {
			pat string
			bit uint64
		}{pat: m, bit: scopeBitFictional})
	}
	for _, m := range hypotheticalMarkers {
		scPats = append(scPats, struct {
			pat string
			bit uint64
		}{pat: m, bit: scopeBitHypothetical})
	}
	for _, p := range delegationPrepositions {
		scPats = append(scPats, struct {
			pat string
			bit uint64
		}{pat: p, bit: scopeBitDelegation})
	}
	for idx, r := range thirdPartyRules {
		bit := uint64(1) << (scopeThirdPartyBaseShift + uint(idx))
		scPats = append(scPats, struct {
			pat string
			bit uint64
		}{pat: r.marker, bit: bit})
		// Also include explicit "给"+marker / "for my "+marker so single-pass handles them cleanly
		scPats = append(scPats, struct {
			pat string
			bit uint64
		}{pat: "给" + r.marker, bit: bit | scopeBitDelegation})
		scPats = append(scPats, struct {
			pat string
			bit uint64
		}{pat: "for my " + r.marker, bit: bit | scopeBitDelegation})
	}
	scopeDFA = newByteDFA(scPats)
}

// ExtractImpacts returns both the 64-bit ImpactMask and human-readable tag slice
// using a single O(N) zero-allocation byte-level Aho-Corasick DFA pass.
func ExtractImpacts(text string) (uint64, []string) {
	mask := impactDFA.MatchMask(text)
	if mask == 0 {
		return ImpactGeneral, maskToTags[0]
	}
	return mask, maskToTags[mask&0xFF]
}

// AnalyzeQueryScope detects hard Entity & Modality boundaries on the Hot Path
// in a single O(N) zero-allocation byte-level DFA pass.
func AnalyzeQueryScope(query string) (string, Modality) {
	m := scopeDFA.MatchMask(query)
	if m == 0 {
		return "user:self", ModalityReal
	}
	if (m & scopeBitFictional) != 0 {
		return "entity:fictional", ModalityFictional
	}
	if (m & scopeBitHypothetical) != 0 {
		return "user:self", ModalityHypothetical
	}
	if (m & scopeBitDelegation) != 0 {
		tpBits := m >> scopeThirdPartyBaseShift
		if tpBits != 0 {
			for idx, r := range thirdPartyRules {
				if (tpBits & (uint64(1) << uint(idx))) != 0 {
					return r.entityID, ModalityThirdParty
				}
			}
		}
	}
	return "user:self", ModalityReal
}
