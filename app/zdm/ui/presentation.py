"""What each job shows, kept apart from GTK so it can be tested."""

from ..models import Job, State

ERRORS = {
    "login_required": "Perlu login atau langganan",
    "drm": "Dilindungi DRM, tidak bisa diunduh",
    "region_blocked": "Tidak tersedia di wilayah Anda",
    "unavailable": "Video tidak tersedia atau sudah dihapus",
    "link_expired": "Link kedaluwarsa. Buka halamannya, lalu klik tombol unduh lagi",
    "network": "Koneksi bermasalah",
    "disk_full": "Ruang penyimpanan tidak cukup",
    "storage_missing": "Drive penyimpanan tidak terpasang",
    "app_missing": "Mesin unduh atau ffmpeg belum terpasang",
    "unsupported": "Situs atau jenis video ini belum didukung",
    "unknown": "Terjadi kesalahan. Coba perbarui yt-dlp di Pengaturan",
}
ACTIONS = {
    State.QUEUED: ["pause", "remove"], State.DOWNLOADING: ["pause", "remove"], State.PROCESSING: [],
    State.PAUSED: ["resume", "remove"], State.DONE: ["play", "folder", "remove"],
    State.FAILED: ["retry", "copy", "remove"],
}


def tab(job: Job) -> str:
    return {State.DONE: "done", State.FAILED: "failed"}.get(job.state, "active")


def actions(job: Job) -> list[str]:
    needs_page = job.state == State.FAILED and job.error_code == "link_expired" and job.page_url
    return (["page"] if needs_page else []) + ACTIONS[job.state]


def error_text(code: str) -> str:
    return ERRORS.get(str(code), ERRORS["unknown"])


def size_text(size: float | None) -> str:
    if not size:
        return ""
    megabytes = size / 1024**2
    if megabytes >= 1024:
        return f"{megabytes / 1024:.1f} GB".replace(".", ",")
    return f"{megabytes:.1f} MB".replace(".", ",") if megabytes < 10 else f"{megabytes:.0f} MB"


def status(job: Job) -> str:
    percent = f"{job.progress * 100:.0f}%" if job.progress is not None else ""
    parts = {
        State.QUEUED: ["Menunggu giliran"],
        State.DOWNLOADING: [percent or "Memulai…", f"{size_text(job.speed)}/dtk" if job.speed else ""],
        State.PROCESSING: ["Menyelesaikan…"],
        State.PAUSED: ["Dijeda", percent],
        State.DONE: ["Selesai", "Tanpa suara" if job.silent else ""],
        State.FAILED: [error_text(job.error_code)],
    }[job.state]
    return " · ".join(part for part in [job.site, *parts] if part)
