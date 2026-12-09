"""Constants of Netatmo Cameras (push)."""

from __future__ import annotations

DOMAIN = "netatmo_camera_push"

CONF_HOME_ID = "home_id"
# Tokens of the login made by the config flow, used once by the first setup.
CONF_INITIAL_TOKENS = "initial_tokens"
TOKEN_STORAGE_VERSION = 1

# Netatmo camera modules: Presence / outdoor (NOC, NOC2), Welcome / indoor (NACamera, NPC).
CAMERA_TYPES = ("NOC", "NOC2", "NACamera", "NPC")

# What a camera's push says it saw (extra_params.event_type), as the event entity's types.
DETECTION_TYPES = ["human", "vehicle", "animal", "movement", "person"]

# A detection push comes several times over the push socket; ids seen lately are skipped.
RECENT_PUSHES = 200

SIGNAL_DETECTION = f"{DOMAIN}_detection_{{entry_id}}_{{camera_id}}"
SIGNAL_RECORDING = f"{DOMAIN}_recording_{{entry_id}}_{{camera_id}}"
SIGNAL_TIMELAPSE = f"{DOMAIN}_timelapse_{{entry_id}}_{{camera_id}}"
