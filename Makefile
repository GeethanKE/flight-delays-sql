.PHONY: db load train bench serve test up
db:     ; docker compose up -d --wait db
load:   ; python -m flightdelay.update --start 2025-01 --mirror
train:  ; python -m flightdelay.train
bench:  ; python -m flightdelay.bench
serve:  ; uvicorn flightdelay.api:app --reload
test:   ; ruff check . && pytest -q
up:     ; docker compose up -d --build db api
