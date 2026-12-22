.PHONY: up demo down check record test
up:      ; docker compose up --build
demo:    ; touch .env && docker compose --env-file .env --env-file demo.env up --build
down:    ; docker compose down
check:   ; docker compose run --rm worker news2alert check-yahoo
record:  ; docker compose run --rm worker news2alert record
test:    ; cd backend && uv run pytest && cd ../frontend && npm test && npm run typecheck
