"""Harmless facts about today, worked out locally."""
from datetime import date, datetime, timedelta, timezone

DAYS = {
    (1, 1): "New Year's Day", (1, 21): "Squirrel Appreciation Day",
    (2, 2): "Groundhog Day", (2, 9): "National Pizza Day",
    (2, 14): "Valentine's Day", (2, 29): "Leap Day", (3, 14): "Pi Day",
    (3, 17): "St. Patrick's Day", (4, 1): "April Fools' Day",
    (4, 22): "Earth Day", (4, 25): "World Penguin Day",
    (5, 20): "World Bee Day", (5, 21): "International Tea Day",
    (5, 23): "World Turtle Day", (5, 25): "Towel Day", (6, 30): "Asteroid Day",
    (7, 4): "Independence Day", (7, 7): "World Chocolate Day",
    (7, 17): "World Emoji Day", (8, 8): "International Cat Day",
    (8, 13): "Left-Handers Day", (9, 19): "Talk Like a Pirate Day",
    (10, 1): "International Coffee Day", (10, 8): "World Octopus Day",
    (10, 23): "Mole Day", (10, 25): "World Pasta Day", (10, 31): "Halloween",
    (11, 3): "Sandwich Day", (12, 4): "National Cookie Day",
    (12, 24): "Christmas Eve", (12, 25): "Christmas Day",
    (12, 31): "New Year's Eve"}
MOONS = ["new moon", "waxing crescent", "first quarter", "waxing gibbous",
         "full moon", "waning gibbous", "last quarter", "waning crescent"]


def nth_weekday(year, month, weekday, n):
    """The nth (or, for n = -1, last) weekday of a month; Monday is 0."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(1)
    return last - timedelta((last.weekday() - weekday) % 7)


def special_day(day):
    moving = {
        nth_weekday(day.year, 1, 0, -1): "Bubble Wrap Appreciation Day",
        nth_weekday(day.year, 6, 4, 1): "National Donut Day",
        nth_weekday(day.year, 7, 6, 3): "National Ice Cream Day",
        nth_weekday(day.year, 11, 3, 4): "Thanksgiving",
        date(day.year, 1, 1) + timedelta(255): "Programmers' Day"}
    return DAYS.get((day.month, day.day)) or moving.get(day)


def moon(now=None):
    now = now or datetime.now(timezone.utc)
    known_new = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    age = ((now - known_new).total_seconds() / 86400) % 29.530588
    return MOONS[int(age / 29.530588 * 8 + 0.5) % 8]
