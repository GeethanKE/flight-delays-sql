"""FastAPI service: uvicorn flightdelay.api:app"""
import logging
from contextlib import asynccontextmanager
from datetime import date, time
from typing import Annotated

import psycopg
from fastapi import FastAPI, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import db
from .predict import UnknownRoute, load_bundle, predict

log = logging.getLogger(__name__)
AirportCode = Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z0-9]{3}$")]
AirlineCode = Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z0-9]{2}$")]


class Flight(BaseModel):
    """Only things printed on a schedule. Unknown fields are refused so nobody sends actual delays."""
    model_config = ConfigDict(extra="forbid")
    airline: AirlineCode
    origin: AirportCode
    destination: AirportCode
    flight_date: date
    scheduled_departure: time = Field(description="local time at origin, HH:MM")
    scheduled_arrival: time = Field(description="local time at destination, HH:MM")
    flight_number: int | None = Field(default=None, gt=0, le=99999)


def create_app(bundle: dict | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.bundle = bundle
        if bundle is None:
            try:
                app.state.bundle = load_bundle()
            except FileNotFoundError:
                log.warning("no model file yet; run python -m flightdelay.train, then restart")
        yield

    app = FastAPI(title="Flight late-arrival predictor", version="1.0.0", lifespan=lifespan)

    @app.get("/health")
    def health(request: Request):
        model = request.app.state.bundle
        if model is None:
            raise HTTPException(503, "model not loaded")
        return {"status": "ok", "model": model["metadata"]["model_version"], "served_by": model["champion"]}

    @app.post("/predict")
    def predict_flight(flight: Flight, request: Request):
        model = request.app.state.bundle
        if model is None:
            raise HTTPException(503, "model not loaded")
        try:
            return predict(model, **flight.model_dump())
        except UnknownRoute as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/routes/{origin}/{destination}")
    def route_history(origin: Annotated[str, Path(pattern="^[A-Za-z0-9]{3}$")],
                      destination: Annotated[str, Path(pattern="^[A-Za-z0-9]{3}$")]):
        try:
            with db.connect(connect_timeout=3) as conn:
                rows = conn.execute("""
                    SELECT f.airline_code, count(*),
                           round(avg((f.arr_delay_min >= 15)::int) * 100, 1)::float
                    FROM flights f
                    JOIN airports o ON o.airport_id = f.origin_airport_id
                    JOIN airports d ON d.airport_id = f.dest_airport_id
                    WHERE o.code = %s AND d.code = %s AND f.arr_delay_min IS NOT NULL
                    GROUP BY f.airline_code ORDER BY 3, 1""",
                                    [origin.upper(), destination.upper()]).fetchall()
        except psycopg.Error as error:
            log.exception("route query failed")
            raise HTTPException(503, "database unavailable") from error
        if not rows:
            raise HTTPException(404, "no flights on that route")
        return [{"airline": a, "flights": n, "late_pct": p} for a, n, p in rows]

    return app


app = create_app()
