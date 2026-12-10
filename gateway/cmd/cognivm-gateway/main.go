package main

import (
	"context"
	"encoding/json"
	"flag"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/maile456/cognivm/gateway/internal/cognivm"
)

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}

func main() {
	addr := flag.String("addr", ":8080", "HTTP listen address")
	baseModel := flag.String("base-model", "gemini-4-v1", "Default base LLM version")
	l1Budget := flag.Int("l1-budget", 2000, "Default L1 Core Resident token budget")
	flag.Parse()

	engine := cognivm.NewMultiTenantEngine(*baseModel, *l1Budget)
	mux := http.NewServeMux()

	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]any{
			"status":       "ok",
			"tenant_count": engine.TenantCount(),
		})
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/ingest", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.IngestRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.Ingest(req))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/recall", func(w http.ResponseWriter, r *http.Request) {
		var req cognivm.RecallRequest
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.Recall(req))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/facts", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Key      string `json:"key"`
			Value    string `json:"value"`
			EntityID string `json:"entity_id"`
			Category string `json:"category"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.RecordExactFact(req.Key, req.Value, req.EntityID, req.Category))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/unlearn/propose", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Topic        string   `json:"topic"`
			RelatedTerms []string `json:"related_terms"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, map[string]any{
			"candidates": vm.ProposeUnlearning(req.Topic, req.RelatedTerms),
		})
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/unlearn/execute", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Topic      string                        `json:"topic"`
			Candidates []cognivm.UnlearningCandidate `json:"candidates"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.ExecuteUnlearning(req.Topic, req.Candidates))
	})

	mux.HandleFunc("POST /v1/tenants/{tenant}/migrate", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			BaseModelVersion string `json:"base_model_version"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, map[string]string{"error": err.Error()})
			return
		}
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		rebuilt := vm.MigrateBaseModel(req.BaseModelVersion)
		writeJSON(w, http.StatusOK, map[string]any{
			"base_model_version": req.BaseModelVersion,
			"rebuilt_pages":      rebuilt,
		})
	})

	mux.HandleFunc("GET /v1/tenants/{tenant}/stats", func(w http.ResponseWriter, r *http.Request) {
		vm := engine.GetOrCreate(r.PathValue("tenant"))
		writeJSON(w, http.StatusOK, vm.Stats())
	})

	srv := &http.Server{
		Addr:              *addr,
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
	}

	go func() {
		log.Printf("CogniVM Go Gateway listening on %s (256-shard lock-striped multi-tenant engine)", *addr)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("server error: %v", err)
		}
	}()

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	<-sigCh
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = srv.Shutdown(ctx)
}
