"""Pydantic models: what a valid event from the Ticketmaster API looks like.

Required fields = the event is useless without them (id, name, date, venue id).
Optional[...] = None means the field is allowed to be missing.
"""
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class TMModel(BaseModel):
    model_config = ConfigDict(extra="ignore")   # ignore fields we don't need


class Named(TMModel):
    id: Optional[str] = None
    name: Optional[str] = None


class Classification(TMModel):
    segment: Optional[Named] = None
    genre: Optional[Named] = None
    subGenre: Optional[Named] = None


class Location(TMModel):
    latitude: Optional[float] = None    # API sends text; pydantic converts to float
    longitude: Optional[float] = None


class Venue(TMModel):
    id: str                              # required
    name: Optional[str] = None
    postalCode: Optional[str] = None
    city: Optional[Named] = None
    location: Optional[Location] = None


class Attraction(TMModel):
    id: str
    name: Optional[str] = None


class Embedded(TMModel):
    venues: list[Venue] = Field(min_length=1)    # at least one venue required
    attractions: list[Attraction] = []


class Start(TMModel):
    localDate: str                       # required
    localTime: Optional[str] = None


class Status(TMModel):
    code: Optional[str] = None           # onsale / offsale / cancelled / rescheduled


class Dates(TMModel):
    start: Start
    status: Optional[Status] = None


class Event(TMModel):
    id: str                              # required
    name: str                            # required
    url: Optional[str] = None
    dates: Dates
    classifications: list[Classification] = []
    embedded: Embedded = Field(alias="_embedded")
