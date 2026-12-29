"""Default plan limits. Seed only; the DB row is the source of truth and admin-editable.
No prices live here. Beta numbers are experiments (see spec section 7).
"internal" is for the people running DataYade: no quotas (UNLIMITED), assigned by an admin on purpose and never
tied to being an admin. Usage is still counted, and the platform-wide spend limit and emergency stop still apply."""
UNLIMITED = 10_000_000   # the largest value a limit can take; the web app shows it as "no limit"

DEFAULT_PLANS = {
    "free": ("Free", {"storage_mb": 2048, "broadcast_minutes": 120, "ai_generations": 5, "ai_voice_minutes": 10,
                       "exports": 10, "max_export_height": 1080, "transcription_minutes": 120, "max_export_minutes": 30, "queue_priority": 0, "max_upload_mb": 500}),
    "creator": ("Creator", {"storage_mb": 20480, "broadcast_minutes": 600, "ai_generations": 30, "ai_voice_minutes": 60,
                             "exports": 100, "max_export_height": 1080, "transcription_minutes": 600, "max_export_minutes": 120, "queue_priority": 1, "max_upload_mb": 2048}),
    "professional": ("Professional", {"storage_mb": 102400, "broadcast_minutes": 3000, "ai_generations": 150, "ai_voice_minutes": 300,
                                       "exports": 500, "max_export_height": 2160, "transcription_minutes": 3000, "max_export_minutes": 240, "queue_priority": 2, "max_upload_mb": 5120}),
    "business": ("Business", {"storage_mb": 512000, "broadcast_minutes": 12000, "ai_generations": 600, "ai_voice_minutes": 1200,
                               "exports": 2000, "max_export_height": 2160, "transcription_minutes": 12000, "max_export_minutes": 480, "queue_priority": 3, "max_upload_mb": 10240}),
    "enterprise": ("Enterprise", {"storage_mb": 5242880, "broadcast_minutes": 100000, "ai_generations": 5000, "ai_voice_minutes": 10000,
                                   "exports": 20000, "max_export_height": 4320, "transcription_minutes": 100000, "max_export_minutes": 1440, "queue_priority": 4, "max_upload_mb": 20480}),
    "internal": ("Internal (no quotas)", {"storage_mb": UNLIMITED, "broadcast_minutes": UNLIMITED, "ai_generations": UNLIMITED,
                                          "ai_voice_minutes": UNLIMITED, "exports": UNLIMITED, "max_export_height": 4320,
                                          "transcription_minutes": UNLIMITED, "max_export_minutes": 1440, "queue_priority": 4,
                                          "max_upload_mb": 20480}),
}
