package main

import (
	"bufio"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestSharedWriteReturns403ForSplitPost(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(denySharedWrite))
	defer server.Close()
	for _, view := range []string{"public_screen", "proactive_push"} {
		t.Run(view, func(t *testing.T) {
			c, err := net.DialTimeout("tcp", server.Listener.Addr().String(), 3*time.Second)
			if err != nil {
				t.Fatal(err)
			}
			defer c.Close()
			if err := c.SetDeadline(time.Now().Add(3 * time.Second)); err != nil {
				t.Fatal(err)
			}
			body := `{"content":"UNAPPROVED_TEST_WRITE"}`
			_, err = fmt.Fprintf(c, "POST /v1/tenants/demo-user/ingest HTTP/1.1\r\nHost: 127.0.0.1\r\nX-CogniVM-Exposure: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n", view, len(body))
			if err != nil {
				t.Fatal(err)
			}
			// Reproduce clients which write the body after sending the headers.
			time.Sleep(10 * time.Millisecond)
			if _, err := io.WriteString(c, body); err != nil {
				t.Fatal(err)
			}
			res, err := http.ReadResponse(bufio.NewReader(c), nil)
			if err != nil {
				t.Fatal(err)
			}
			defer res.Body.Close()
			answer, err := io.ReadAll(res.Body)
			if err != nil || res.StatusCode != http.StatusForbidden || strings.Contains(string(answer), "UNAPPROVED_TEST_WRITE") {
				t.Fatalf("unexpected rejection: status=%d err=%v", res.StatusCode, err)
			}
		})
	}
}
