"""Surround / sound modes (Telnet MS* via HTTP formiPhoneAppDirect.xml)."""

from __future__ import annotations

from dataclasses import dataclass

CATEGORY_MOVIE = "movie"
CATEGORY_MUSIC = "music"
CATEGORY_GAME = "game"
CATEGORY_DIRECT = "direct"

SOUND_MODE_CATEGORY_IDS = (
    CATEGORY_MOVIE,
    CATEGORY_MUSIC,
    CATEGORY_GAME,
    CATEGORY_DIRECT,
)


@dataclass(frozen=True, slots=True)
class SoundModeOption:
    """UI label and MS parameter (MS + ms_token)."""

    label: str
    ms_token: str


CATEGORY_ENTITY_NAMES: dict[str, str] = {
    CATEGORY_MOVIE: "Surround Film",
    CATEGORY_MUSIC: "Surround Musik",
    CATEGORY_GAME: "Surround Spiel",
    CATEGORY_DIRECT: "Surround Direkt",
}

# Aus Denon CY2022-Telnet-Referenz; ms_token = Teil nach „MS“ (Leerzeichen erlaubt).
SOUND_MODES_BY_CATEGORY: dict[str, tuple[SoundModeOption, ...]] = {
    CATEGORY_MOVIE: (
        SoundModeOption("Film (zuletzt)", "MOVIE"),
        SoundModeOption("Dolby Atmos", "DOLBY ATMOS"),
        SoundModeOption("Dolby Surround", "DOLBY AUDIO-DSUR"),
        SoundModeOption("Dolby Digital", "DOLBY AUDIO-DD"),
        SoundModeOption("Dolby TrueHD", "DOLBY AUDIO-TRUEHD"),
        SoundModeOption("DTS Surround", "DTS SURROUND"),
        SoundModeOption("DTS:X", "DTS:X"),
        SoundModeOption("DTS Neural:X", "NEURAL:X"),
        SoundModeOption("DTS Virtual:X", "VIRTUAL:X"),
        SoundModeOption("Auro-3D", "AURO3D"),
        SoundModeOption("Auro-2D Surround", "AURO2DSURR"),
        SoundModeOption("Multi Ch In", "MULTI CH IN"),
        SoundModeOption("Multi Ch Stereo", "MCH STEREO"),
        SoundModeOption("Rock Arena", "ROCK ARENA"),
        SoundModeOption("Jazz Club", "JAZZ CLUB"),
        SoundModeOption("All Zone Stereo", "ALL ZONE STEREO"),
    ),
    CATEGORY_MUSIC: (
        SoundModeOption("Musik (zuletzt)", "MUSIC"),
        SoundModeOption("Stereo", "STEREO"),
        SoundModeOption("Multi Ch Stereo", "MCH STEREO"),
        SoundModeOption("Rock Arena", "ROCK ARENA"),
        SoundModeOption("Jazz Club", "JAZZ CLUB"),
        SoundModeOption("All Zone Stereo", "ALL ZONE STEREO"),
    ),
    CATEGORY_GAME: (
        SoundModeOption("Game", "GAME"),
        SoundModeOption("Stereo", "STEREO"),
        SoundModeOption("Multi Ch Stereo", "MCH STEREO"),
    ),
    CATEGORY_DIRECT: (
        SoundModeOption("Direct", "DIRECT"),
        SoundModeOption("Pure Direct", "PURE DIRECT"),
        SoundModeOption("Stereo", "STEREO"),
        SoundModeOption("Auto", "AUTO"),
    ),
}


def _normalize_mode(value: str) -> str:
    return " ".join(value.upper().split())


def ms_token_for_label(category: str, label: str) -> str | None:
    for option in SOUND_MODES_BY_CATEGORY.get(category, ()):
        if option.label == label:
            return option.ms_token
    return None


def match_label_for_status(
    category: str,
    status: str | None,
) -> str | None:
    """Map GetSurroundModeStatus display name to a category option label."""
    if not status:
        return None
    norm = _normalize_mode(status)
    for option in SOUND_MODES_BY_CATEGORY.get(category, ()):
        if _normalize_mode(option.ms_token) == norm:
            return option.label
        if _normalize_mode(option.label) == norm:
            return option.label
    # Teilstring (AVR liefert z. B. „Dolby Atmos“)
    for option in SOUND_MODES_BY_CATEGORY.get(category, ()):
        if _normalize_mode(option.label) in norm or norm in _normalize_mode(option.ms_token):
            return option.label
    return None