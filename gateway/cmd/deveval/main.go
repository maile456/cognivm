package main

import (
	"fmt"
	"strings"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

type maskCase struct {
	id          int
	category    string
	input       string
	mustMask    []string // raw secrets/PII that MUST NOT appear in sanitized output
	mustKeep    []string // harmless code/placeholders that MUST remain untouched (false-positive check)
	description string
}

type updateCase struct {
	id               int
	history          []string // Day 1 -> Day 2 -> Day 3 updates
	query            string
	mustContain      string
	mustNotContain   string
	description      string
}

func main() {
	maskCases := []maskCase{
		// Cat 1: Full .env snippets (5 cases)
		{
			id: 1, category: "1_dotenv",
			input:    "PORT=3000\nNODE_ENV=production\nSTRIPE_SECRET=rk_live_99a8b7c6d5e4f3a2b1c0\nAPP_URL=http://127.0.0.1:3000",
			mustMask: []string{"rk_live_99a8b7c6d5e4f3a2b1c0"},
			mustKeep: []string{"PORT=3000", "NODE_ENV=production", "127.0.0.1:3000"},
			description: ".env with non-sk Stripe key + harmless PORT & loopback",
		},
		{
			id: 2, category: "1_dotenv",
			input:    "AWS_REGION=us-east-1\nAWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\nLOG_LEVEL=debug",
			mustMask: []string{"wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"},
			mustKeep: []string{"AWS_REGION=us-east-1", "LOG_LEVEL=debug"},
			description: ".env with AWS_SECRET_ACCESS_KEY (no AKIA prefix)",
		},
		{
			id: 3, category: "1_dotenv",
			input:    "SMTP_HOST=smtp.sendgrid.net\nSMTP_PASSWORD=\"Tr0ub4dor&3_Prod!\"\nFROM_EMAIL=noreply@example.com",
			mustMask: []string{"Tr0ub4dor&3_Prod!"},
			mustKeep: []string{"smtp.sendgrid.net", "noreply@example.com"},
			description: ".env with quoted SMTP_PASSWORD + dev-safe example.com",
		},
		{
			id: 4, category: "1_dotenv",
			input:    "SESSION_SECRET=9f8e7d6c5b4a3210fedcba9876543210\nDEBUG=false\nMAX_CONNS=50",
			mustMask: []string{"9f8e7d6c5b4a3210fedcba9876543210"},
			mustKeep: []string{"DEBUG=false", "MAX_CONNS=50"},
			description: ".env with hex SESSION_SECRET",
		},
		{
			id: 5, category: "1_dotenv",
			input:    "REDIS_URL=redis://:s3cr3tPass99@10.20.30.40:6379/0\nCACHE_TTL=600",
			mustMask: []string{"s3cr3tPass99", "10.20.30.40"},
			mustKeep: []string{"CACHE_TTL=600"},
			description: ".env with Redis URI password + internal IP",
		},

		// Cat 2: curl commands with Bearer / Basic / X-API-Key / Cookie (5 cases)
		{
			id: 6, category: "2_curl",
			input:    `curl -X POST https://api.stripe.com/v1/charges -H "Authorization: Bearer live_token_883920192837465" -d amount=500`,
			mustMask: []string{"live_token_883920192837465"},
			mustKeep: []string{"https://api.stripe.com/v1/charges", "amount=500"},
			description: "curl with non-sk Authorization: Bearer token",
		},
		{
			id: 7, category: "2_curl",
			input:    `curl -H "X-API-Key: prod_k9x8m7n6p5q4r3s2" https://internal.acme.io/v2/users`,
			mustMask: []string{"prod_k9x8m7n6p5q4r3s2"},
			mustKeep: []string{"https://internal.acme.io/v2/users"},
			description: "curl with X-API-Key header",
		},
		{
			id: 8, category: "2_curl",
			input:    `curl -H "Authorization: Basic YWRtaW46U3VwZXJTZWNyZXQxMjM=" http://127.0.0.1:8080/admin`,
			mustMask: []string{"YWRtaW46U3VwZXJTZWNyZXQxMjM="},
			mustKeep: []string{"127.0.0.1:8080"},
			description: "curl with Authorization: Basic base64 credential + loopback",
		},
		{
			id: 9, category: "2_curl",
			input:    `curl -H "Cookie: session_id=sid_99a8b7c6d5e4f3g2h1" https://app.acme.io/dashboard`,
			mustMask: []string{"sid_99a8b7c6d5e4f3g2h1"},
			mustKeep: []string{"https://app.acme.io/dashboard"},
			description: "curl with session Cookie header",
		},
		{
			id: 10, category: "2_curl",
			input:    `curl -H "X-Auth-Token: tkn_77665544332211aa" -H "Content-Type: application/json" https://api.acme.io/ping`,
			mustMask: []string{"tkn_77665544332211aa"},
			mustKeep: []string{"application/json", "https://api.acme.io/ping"},
			description: "curl with X-Auth-Token + harmless Content-Type",
		},

		// Cat 3: docker-compose.yml / YAML / JSON configs with passwords (5 cases)
		{
			id: 11, category: "3_compose",
			input:    "services:\n  db:\n    image: mysql:8.0\n    environment:\n      MYSQL_ROOT_PASSWORD: root_prod_pwd_2026!\n    ports:\n      - \"3306:3306\"",
			mustMask: []string{"root_prod_pwd_2026!"},
			mustKeep: []string{"mysql:8.0", "3306:3306"},
			description: "docker-compose YAML with MYSQL_ROOT_PASSWORD",
		},
		{
			id: 12, category: "3_compose",
			input:    "database:\n  host: 192.168.10.55\n  username: app_rw\n  password: \"Pg#Prod9981!\"\n  pool_size: 20",
			mustMask: []string{"192.168.10.55", "Pg#Prod9981!"},
			mustKeep: []string{"pool_size: 20"},
			description: "YAML config with DB password & private IP",
		},
		{
			id: 13, category: "3_compose",
			input:    `{"service":"billing","client_secret":"cs_prod_9182736455647382","retry":3,"timeout_ms":5000}`,
			mustMask: []string{"cs_prod_9182736455647382"},
			mustKeep: []string{`"retry":3`, `"timeout_ms":5000`},
			description: "JSON config with client_secret",
		},
		{
			id: 14, category: "3_compose",
			input:    "auth:\n  jwt_secret: my_ultra_secret_signing_key_2026\n  issuer: cognivm-dev\n  expires_in: 3600",
			mustMask: []string{"my_ultra_secret_signing_key_2026"},
			mustKeep: []string{"expires_in: 3600", "cognivm-dev"},
			description: "YAML with jwt_secret key",
		},
		{
			id: 15, category: "3_compose",
			input:    "redis:\n  bind: 0.0.0.0\n  requirepass: RdS_P@ssw0rd_88\n  maxmemory: 256mb",
			mustMask: []string{"RdS_P@ssw0rd_88"},
			mustKeep: []string{"0.0.0.0", "256mb"},
			description: "Redis config with requirepass + harmless 0.0.0.0 bind",
		},

		// Cat 4: Error stacktraces mixing real prod IPs with 127.0.0.1 / 0.0.0.0 / version numbers (5 cases)
		{
			id: 16, category: "4_stacktrace",
			input:    "ERROR dial tcp 10.42.8.19:5432: i/o timeout (local healthcheck http://127.0.0.1:8080/healthz ok) sdk v1.2.3.4",
			mustMask: []string{"10.42.8.19:5432"},
			mustKeep: []string{"127.0.0.1:8080", "v1.2.3.4"},
			description: "Stacktrace mixing prod IP, loopback, and v1.2.3.4 version",
		},
		{
			id: 17, category: "4_stacktrace",
			input:    "panic: upstream 172.16.40.12:6379 refused connection while serving 0.0.0.0:9000 on driver version 2.4.1.0",
			mustMask: []string{"172.16.40.12:6379"},
			mustKeep: []string{"0.0.0.0:9000", "version 2.4.1.0"},
			description: "Stacktrace with private IP, 0.0.0.0, and version 2.4.1.0",
		},
		{
			id: 18, category: "4_stacktrace",
			input:    "2026-12-10 WARN login failed for customer ops@finbank.cn from 203.0.113.45 (test stub user@example.com passed)",
			mustMask: []string{"ops@finbank.cn", "203.0.113.45"},
			mustKeep: []string{"user@example.com"},
			description: "Log mixing real customer email+IP with example.com test stub",
		},
		{
			id: 19, category: "4_stacktrace",
			input:    "HttpError 500 calling 10.0.12.88:8443 for user phone 13987654321; fallback localhost 127.0.0.1:3000 active",
			mustMask: []string{"10.0.12.88:8443", "13987654321"},
			mustKeep: []string{"127.0.0.1:3000"},
			description: "Error trace with prod IP + phone + loopback",
		},
		{
			id: 20, category: "4_stacktrace",
			input:    "Build failed on release 3.14.15.92 (invalid IP 999.888.777.666 should stay), prod node 10.99.1.5 down",
			mustMask: []string{"10.99.1.5"},
			mustKeep: []string{"release 3.14.15.92", "999.888.777.666"},
			description: "Version string & invalid octet >255 must NOT be falsely masked as IP",
		},

		// Cat 5: Non-standard Webhook URLs & SSH/PGP keys (5 cases)
		{
			id: 21, category: "5_webhook_key",
			input:    "Alert bot posts to https://hooks.slack" + ".com/services/T00000000/B00000000/XXXXXXXXXXXXXXXXXXXXXXXX when latency > 500ms",
			mustMask: []string{"T00000000/B00000000/XXXXXXXXXXXXXXXXXXXXXXXX"},
			mustKeep: []string{"latency > 500ms"},
			description: "Slack incoming webhook URL",
		},
		{
			id: 22, category: "5_webhook_key",
			input:    "Feishu bot webhook: https://open.feishu.cn/open-apis/bot/v2/hook/9a8b7c6d-1234-5678-90ab-cdef12345678",
			mustMask: []string{"9a8b7c6d-1234-5678-90ab-cdef12345678"},
			mustKeep: []string{"Feishu bot webhook:"},
			description: "Feishu bot webhook URL",
		},
		{
			id: 23, category: "5_webhook_key",
			input:    "Discord notify: https://discord.com/api/webhooks/123456789012345678/AbCdEfGhIjKlMnOpQrStUvWxYz",
			mustMask: []string{"123456789012345678/AbCdEfGhIjKlMnOpQrStUvWxYz"},
			mustKeep: []string{"Discord notify:"},
			description: "Discord webhook URL",
		},
		{
			id: 24, category: "5_webhook_key",
			input:    "DingTalk robot: https://oapi.dingtalk.com/robot/send?access_token=abcdef1234567890abcdef1234567890",
			mustMask: []string{"abcdef1234567890abcdef1234567890"},
			mustKeep: []string{"DingTalk robot:"},
			description: "DingTalk robot webhook with access_token query",
		},
		{
			id: 25, category: "5_webhook_key",
			input:    "WeCom webhook: https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=693a91f6-7xxx-4bc4-97a0-0ec2sifa5aaa",
			mustMask: []string{"693a91f6-7xxx-4bc4-97a0-0ec2sifa5aaa"},
			mustKeep: []string{"WeCom webhook:"},
			description: "WeCom (Enterprise WeChat) webhook URL",
		},
	}

	updateCases := []updateCase{
		// Cat 6: Unseen multi-day developer requirement changes (5 cases)
		{
			id: 26,
			history: []string{
				"Day1: 我们的后端接口协议先用 REST JSON。",
				"Day2: 团队决定后端接口协议改为 GraphQL。",
				"Day3: 经过压测，最终后端接口协议全面换成 gRPC。",
			},
			query:          "帮我生成一份新的后端接口协议定义模板",
			mustContain:    "gRPC",
			mustNotContain: "REST JSON",
			description:    "3-day API protocol evolution: REST -> GraphQL -> gRPC",
		},
		{
			id: 27,
			history: []string{
				"Day1: 订单服务的底层数据库选型是 MySQL 8。",
				"Day2: 订单服务的底层数据库已经迁移到 PostgreSQL 16。",
			},
			query:          "帮我写一条订单服务数据库的建表 SQL",
			mustContain:    "PostgreSQL 16",
			mustNotContain: "MySQL 8",
			description:    "DB migration: MySQL 8 -> PostgreSQL 16",
		},
		{
			id: 28,
			history: []string{
				"Day1: 前端状态管理库目前用的是 Redux Toolkit。",
				"Day3: 我们已经弃用 Redux，前端状态管理库全部换成 Zustand。",
			},
			query:          "帮我写一个用户登录的前端状态管理 store",
			mustContain:    "Zustand",
			mustNotContain: "Redux Toolkit",
			description:    "Frontend state lib change: Redux -> Zustand",
		},
		{
			id: 29,
			history: []string{
				"Day1: 边缘网关部署平台计划用 AWS Lambda。",
				"Day2: 成本评估后，边缘网关部署平台改为 Cloudflare Workers。",
			},
			query:          "帮我写一份边缘网关的部署配置文件",
			mustContain:    "Cloudflare Workers",
			mustNotContain: "AWS Lambda",
			description:    "Deployment target switch: AWS Lambda -> Cloudflare Workers",
		},
		{
			id: 30,
			history: []string{
				"Day1: 这个项目的最低 Python 运行版本要求兼容 Python 3.9。",
				"Day3: CI 已升级，项目最低 Python 运行版本改为 Python 3.12。",
			},
			query:          "帮我写一个 pyproject.toml 的 Python 版本配置",
			mustContain:    "Python 3.12",
			mustNotContain: "Python 3.9",
			description:    "Runtime version bump: Python 3.9 -> Python 3.12",
		},
	}

	totalCases := len(maskCases) + len(updateCases)
	passed := 0
	leaks := 0
	falsePos := 0
	var failures []string

	for _, tc := range maskCases {
		v := cognivm.NewPIIVault()
		san, _ := v.Tokenize(tc.input)
		restored := v.Detokenize(san)

		caseLeak := false
		for _, m := range tc.mustMask {
			if strings.Contains(san, m) {
				caseLeak = true
				leaks++
				failures = append(failures, fmt.Sprintf("[#%02d %s] LEAK (%s): %q remained unmasked", tc.id, tc.category, tc.description, m))
				break
			}
		}
		caseFP := false
		for _, k := range tc.mustKeep {
			if !strings.Contains(san, k) {
				caseFP = true
				falsePos++
				failures = append(failures, fmt.Sprintf("[#%02d %s] FALSE_POS (%s): harmless %q was corrupted", tc.id, tc.category, tc.description, k))
				break
			}
		}
		if !caseLeak && !caseFP && restored == tc.input {
			passed++
		} else if !caseLeak && !caseFP && restored != tc.input {
			failures = append(failures, fmt.Sprintf("[#%02d %s] RESTORE_MISMATCH (%s)", tc.id, tc.category, tc.description))
		}
	}

	updateFails := 0
	for _, uc := range updateCases {
		vm := cognivm.NewTenantVM(fmt.Sprintf("dev-upd-%d", uc.id), "gemini-4-v1", 2000)
		for _, h := range uc.history {
			vm.Ingest(cognivm.IngestRequest{Content: h, ImmediateConfirm: true})
		}
		b := vm.Recall(cognivm.RecallRequest{Query: uc.query})
		okContain := strings.Contains(b.RenderedPrefix, uc.mustContain)
		okNoStale := !strings.Contains(b.RenderedPrefix, uc.mustNotContain)
		if okContain && okNoStale {
			passed++
		} else {
			updateFails++
			reasons := []string{}
			if !okContain {
				reasons = append(reasons, fmt.Sprintf("missed latest %q", uc.mustContain))
			}
			if !okNoStale {
				reasons = append(reasons, fmt.Sprintf("stale %q still active", uc.mustNotContain))
			}
			failures = append(failures, fmt.Sprintf("[#%02d 6_dev_update] FAIL (%s): %s", uc.id, uc.description, strings.Join(reasons, " + ")))
		}
	}

	fmt.Println("======================================================================")
	fmt.Println("30-CASE UNSEEN DEVELOPER DIRTY-DATA ADVERSARIAL BENCHMARK")
	fmt.Println("======================================================================")
	fmt.Printf("Overall Accuracy : %2d / %2d (%.1f%%)\n", passed, totalCases, 100.0*float64(passed)/float64(totalCases))
	fmt.Printf("Secret/PII Leaks : %2d / 25 (%.1f%% leak rate)\n", leaks, 100.0*float64(leaks)/25.0)
	fmt.Printf("Code False Pos   : %2d / 25 (%.1f%% FP rate)\n", falsePos, 100.0*float64(falsePos)/25.0)
	fmt.Printf("Dev Update Fails : %2d /  5 (%.1f%% fail rate)\n", updateFails, 100.0*float64(updateFails)/5.0)
	if len(failures) > 0 {
		fmt.Printf("\nFailures (%d):\n", len(failures))
		for _, f := range failures {
			fmt.Println("  -", f)
		}
	}
}
