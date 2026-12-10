package cognivm

import (
	"regexp"
	"strconv"
	"strings"
)

// Bucketed / Range-Preserving Semantic Pseudonymization:
// Unlike naive masking ("168/105" -> "<Health_1>") which destroys clinical or financial
// reasoning utility for cloud LLMs, CogniVM replaces exact personal measurements with
// clinically/economically meaningful range buckets (e.g. "<BP_STAGE2_HIGH_1>", "<INCOME_20K_35K_1>").
// Exact values remain strictly in local PIIVault memory and are seamlessly restored on return.

var (
	reBloodPressure = regexp.MustCompile(`(?i)((?:血压|高压/低压|blood\s*pressure|\bbp)\s*[:：=]?\s*)(\d{2,3}\s*/\s*\d{2,3}(?:\s*mmhg)?)`)
	reMonthlyIncome = regexp.MustCompile(`(?i)((?:月薪|月收入|工资|薪资|monthly\s*salary|monthly\s*income)\s*[:：=]?\s*(?:¥|￥|\$|rmb\s*)?)(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*[kK万wW]|\d{4,6})((?:\s*元|\s*块)?)`)
	reAnnualIncome  = regexp.MustCompile(`(?i)((?:年薪|年收入|annual\s*salary|annual\s*income)\s*[:：=]?\s*(?:¥|￥|\$|rmb\s*)?)(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?\s*[kK万wW]|\d{5,7})((?:\s*元)?)`)
	reGlucose       = regexp.MustCompile(`(?i)((?:空腹血糖|餐后血糖|血糖|fasting\s*glucose|blood\s*sugar)\s*[:：=]?\s*)(\d{1,2}\.\d{1,2}(?:\s*mmol/[lL])?)`)
	reBirthDate     = regexp.MustCompile(`(?i)((?:出生日期|生日|生于|date\s*of\s*birth|\bdob)\s*[:：=]?\s*)((?:19|20)\d{2}[-/年]\d{1,2}[-/月]\d{1,2}日?)`)
)

func hasBucketHint(text string) bool {
	low := strings.ToLower(text)
	for _, h := range []string{
		"血压", "blood pressure", "bp",
		"月薪", "月收入", "工资", "薪资", "年薪", "年收入", "salary", "income",
		"血糖", "glucose", "blood sugar",
		"出生日期", "生日", "生于", "date of birth", "dob",
	} {
		if strings.Contains(low, h) {
			return true
		}
	}
	return false
}

func classifyBPBucket(raw string) string {
	clean := strings.ToLower(strings.ReplaceAll(strings.TrimSuffix(strings.TrimSpace(raw), "mmhg"), " ", ""))
	parts := strings.Split(clean, "/")
	if len(parts) != 2 {
		return "BP_READING"
	}
	sys, err1 := strconv.Atoi(parts[0])
	dia, err2 := strconv.Atoi(parts[1])
	if err1 != nil || err2 != nil {
		return "BP_READING"
	}
	switch {
	case sys >= 180 || dia >= 120:
		return "BP_CRISIS"
	case sys >= 140 || dia >= 90:
		return "BP_STAGE2_HIGH"
	case sys >= 130 || dia >= 80:
		return "BP_STAGE1_HIGH"
	case sys >= 120 && dia < 80:
		return "BP_ELEVATED"
	default:
		return "BP_NORMAL"
	}
}

func parseCNYNumber(raw string) float64 {
	s := strings.ToLower(strings.ReplaceAll(strings.TrimSpace(raw), ",", ""))
	mult := 1.0
	switch {
	case strings.HasSuffix(s, "万") || strings.HasSuffix(s, "w"):
		mult = 10000.0
		s = strings.TrimRight(s, "万w")
	case strings.HasSuffix(s, "k"):
		mult = 1000.0
		s = strings.TrimRight(s, "k")
	}
	v, err := strconv.ParseFloat(strings.TrimSpace(s), 64)
	if err != nil {
		return 0
	}
	return v * mult
}

func classifyMonthlyIncomeBucket(raw string) string {
	v := parseCNYNumber(raw)
	switch {
	case v <= 0:
		return "INCOME_RANGE"
	case v < 10000:
		return "INCOME_UNDER_10K"
	case v < 20000:
		return "INCOME_10K_20K"
	case v < 35000:
		return "INCOME_20K_35K"
	case v < 60000:
		return "INCOME_35K_60K"
	default:
		return "INCOME_60K_PLUS"
	}
}

func classifyAnnualIncomeBucket(raw string) string {
	v := parseCNYNumber(raw)
	switch {
	case v <= 0:
		return "ANNUAL_INCOME"
	case v < 150000:
		return "ANNUAL_INCOME_UNDER_150K"
	case v < 300000:
		return "ANNUAL_INCOME_150K_300K"
	case v < 600000:
		return "ANNUAL_INCOME_300K_600K"
	default:
		return "ANNUAL_INCOME_600K_PLUS"
	}
}

func classifyGlucoseBucket(raw string) string {
	s := strings.ToLower(strings.TrimSpace(raw))
	s = strings.TrimSpace(strings.TrimSuffix(s, "mmol/l"))
	v, err := strconv.ParseFloat(s, 64)
	if err != nil {
		return "GLUCOSE_READING"
	}
	switch {
	case v >= 7.0:
		return "GLUCOSE_HIGH"
	case v >= 6.1:
		return "GLUCOSE_PREDIABETIC"
	case v < 3.9:
		return "GLUCOSE_LOW"
	default:
		return "GLUCOSE_NORMAL"
	}
}

func classifyBirthYearBucket(raw string) string {
	if len(raw) < 4 {
		return "BIRTH_DATE"
	}
	yr, err := strconv.Atoi(raw[:4])
	if err != nil {
		return "BIRTH_DATE"
	}
	decade := (yr / 10) * 10
	half := "EARLY"
	if yr%10 >= 5 {
		half = "LATE"
	}
	return "BIRTH_" + half + "_" + strconv.Itoa(decade%100) + "S"
}

func replaceBucketSubmatch(re *regexp.Regexp, text string, classifier func(string) string, v *PIIVault) (string, int) {
	locs := re.FindAllStringSubmatchIndex(text, -1)
	if len(locs) == 0 {
		return text, 0
	}
	var sb strings.Builder
	sb.Grow(len(text))
	last := 0
	n := 0
	for _, loc := range locs {
		vStart, vEnd := loc[4], loc[5]
		val := strings.TrimSpace(text[vStart:vEnd])
		if val == "" || isPlaceholderToken(val) {
			continue
		}
		bucketType := classifier(val)
		sb.WriteString(text[last:vStart])
		sb.WriteString(v.intern(bucketType, val))
		last = vEnd
		n++
	}
	if n == 0 {
		return text, 0
	}
	sb.WriteString(text[last:])
	return sb.String(), n
}

func tokenizeBucketedSensitive(text string, v *PIIVault) (string, int) {
	if !hasBucketHint(text) {
		return text, 0
	}
	out := text
	total := 0
	var n int
	out, n = replaceBucketSubmatch(reBloodPressure, out, classifyBPBucket, v)
	total += n
	out, n = replaceBucketSubmatch(reMonthlyIncome, out, classifyMonthlyIncomeBucket, v)
	total += n
	out, n = replaceBucketSubmatch(reAnnualIncome, out, classifyAnnualIncomeBucket, v)
	total += n
	out, n = replaceBucketSubmatch(reGlucose, out, classifyGlucoseBucket, v)
	total += n
	out, n = replaceBucketSubmatch(reBirthDate, out, classifyBirthYearBucket, v)
	total += n
	return out, total
}
