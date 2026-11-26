"""26/11: Mail AI không bị ngắt giữa hồ sơ khi Dừng / khi Chuẩn bị khởi động lại."""
from web.runner.manager import MAINT_STOP_ERROR, RESTART_ERROR, interrupted_by_restart
from web.tasks import task_catalog


def test_restart_markers_resume():
    assert interrupted_by_restart("failed", RESTART_ERROR)          # tắt cứng server
    assert interrupted_by_restart("stopped", MAINT_STOP_ERROR)      # tự dừng khi chuẩn bị khởi động lại


def test_user_stop_not_resumed():
    assert not interrupted_by_restart("stopped", "Người dùng đã dừng tiến trình.")
    assert not interrupted_by_restart("failed", MAINT_STOP_ERROR)
    assert not interrupted_by_restart("completed", "")


def test_mail_ai_waits_longer_than_longest_case():
    tasks = task_catalog()
    assert tasks["xu_ly_mail_ai"].stop_grace_seconds >= 360        # 1 hồ sơ dài nhất ~350s (log 26/11)
    assert tasks["xu_ly_mail_ai"].kind == "continuous"
    assert tasks["cau_hinh_truc"].stop_grace_seconds == 0          # task khác giữ mặc định 20s
