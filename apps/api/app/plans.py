"""Default plan limits. Seed only; the DB row is the source of truth and admin-editable.
No prices live here. Beta numbers are experiments (see spec section 7)."""
DEFAULT_PLANS = {
    "free": ("Free", {"storage_mb": 2048, "broadcast_minutes": 120, "ai_generations": 5,
                       "exports": 10, "max_export_height": 1080, "transcription_minutes": 120, "max_export_minutes": 30, "queue_priority": 0, "max_upload_mb": 500}),
    "creator": ("Creator", {"storage_mb": 20480, "broadcast_minutes": 600, "ai_generations": 30,
                             "exports": 100, "max_export_height": 1080, "transcription_minutes": 600, "max_export_minutes": 120, "queue_priority": 1, "max_upload_mb": 2048}),
    "professional": ("Professional", {"storage_mb": 102400, "broadcast_minutes": 3000, "ai_generations": 150,
                                       "exports": 500, "max_export_height": 2160, "transcription_minutes": 3000, "max_export_minutes": 240, "queue_priority": 2, "max_upload_mb": 5120}),
    "business": ("Business", {"storage_mb": 512000, "broadcast_minutes": 12000, "ai_generations": 600,
                               "exports": 2000, "max_export_height": 2160, "transcription_minutes": 12000, "max_export_minutes": 480, "queue_priority": 3, "max_upload_mb": 10240}),
    "enterprise": ("Enterprise", {"storage_mb": 5242880, "broadcast_minutes": 100000, "ai_generations": 5000,
                                   "exports": 20000, "max_export_height": 4320, "transcription_minutes": 100000, "max_export_minutes": 1440, "queue_priority": 4, "max_upload_mb": 20480}),
}
