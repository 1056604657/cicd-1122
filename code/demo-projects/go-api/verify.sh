set -eu
export GOENV=off GOWORK=off GOTOOLCHAIN=local
export GOPROXY=https://packages.example.invalid/repository/go
export GOSUMDB='sum.golang.org https://packages.example.invalid/repository/sumdb'
export GOPRIVATE='' GONOPROXY=none GONOSUMDB=none GOVCS='*:off'
go telemetry off
test -z "$(gofmt -l *.go)"
go mod verify
go vet -tags=nomsgpack ./...
go test -count=1 -mod=readonly -tags=nomsgpack -coverprofile=coverage.out ./...
go tool cover -func=coverage.out | awk '/^total:/{print; good=$3+0>=75} END{exit !good}'
mkdir image
CGO_ENABLED=0 go build -mod=readonly -tags=nomsgpack -trimpath -buildvcs=false -ldflags="-s -w -X main.revision=$CI_COMMIT_SHA" -o image/api .
