package main

import (
	"net/http/httptest"
	"strings"
	"testing"
)

func TestRoutes(t *testing.T) {
	t.Setenv("APP_ENV", "stg")
	r := router()
	for path, want := range map[string]string{"/healthz": "ok", "/readyz": "ok", "/version": "local", "/": "stg", "/missing": "404"} {
		w := httptest.NewRecorder()
		r.ServeHTTP(w, httptest.NewRequest("GET", path, nil))
		if !strings.Contains(w.Body.String(), want) {
			t.Fatalf("%s: %s", path, w.Body.String())
		}
	}
}
