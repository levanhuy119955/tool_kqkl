import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from task_gan_thu import spam_check


def test_vn_khong_dau_khong_phai_rac():
    assert spam_check("Cong Ty Hong Chau", "", "", "")[0] is False
    assert spam_check("Re: hoa don thang 11", "please check", "Nguyen A", "a@gmail.com")[0] is False


def test_khong_ten_nguoi_gui_khong_phai_rac():
    assert spam_check("Invoice", "please pay", "", "x@abc.com")[0] is False


def test_rac_tieng_anh_van_la_rac():
    assert spam_check("You won a prize", "click here", "Lucky Draw", "x@abc.com")[0] is True
    assert spam_check("Password Alert", "verify now", "E-mail Helpdesk bkav.com", "x@evil.com")[0] is True
