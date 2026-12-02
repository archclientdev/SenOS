from __future__ import annotations

import pytest

from senos.installer.config import KEYBOARDS, InstallConfig, confirm_phrase, validate
from senos.installer.disks import demo_disks

GOOD = {"disk": "/dev/nvme0n1", "username": "sen", "password": "matkhau-123"}


def errors_for(**changes: object) -> dict[str, str]:
    return validate(InstallConfig.from_dict({**GOOD, **changes}), demo_disks())


def test_defaults_are_valid_for_vietnam() -> None:
    config = InstallConfig.from_dict(GOOD)
    assert errors_for() == {}
    assert (config.locale, config.timezone) == ("vi_VN.UTF-8", "Asia/Ho_Chi_Minh")
    assert config.android is True and config.nvidia is False


def test_password_is_hidden_from_repr() -> None:
    assert "matkhau" not in repr(InstallConfig.from_dict(GOOD))


@pytest.mark.parametrize("data", [None, [], "text", 3])
def test_only_objects_are_accepted(data: object) -> None:
    with pytest.raises(ValueError):
        InstallConfig.from_dict(data)


@pytest.mark.parametrize(
    "changes", [{"nvidia": "yes"}, {"android": 1}, {"username": 5}, {"disk": None}]
)
def test_wrong_types_are_rejected(changes: dict) -> None:
    with pytest.raises(ValueError, match="sai kiểu"):
        InstallConfig.from_dict({**GOOD, **changes})


def test_unknown_keys_are_ignored_and_missing_ones_reported() -> None:
    config = InstallConfig.from_dict({"extra": 1})
    assert {"disk", "username", "password"} <= set(validate(config, demo_disks()))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("disk", "/dev/sdz"),
        ("disk", "/dev/sdb"),  # blocked: it is the installation USB
        ("username", "Sen"),
        ("username", "1sen"),
        ("username", "sen sen"),
        ("username", "sen;reboot"),
        ("username", "a" * 33),
        ("username", "root"),
        ("username", "wheel"),
        ("username", "systemd-x"),
        ("username", "sen\n"),
        ("password", "12345"),
        ("password", "abc\ndef:ghi"),
        ("password", "x" * 300),
        ("full_name", "a:b"),
        ("full_name", "a,b"),
        ("full_name", "a\nb"),
        ("hostname", "-sen"),
        ("hostname", "sen_os"),
        ("hostname", ""),
        ("filesystem", "ntfs"),
        ("locale", "xx_XX.UTF-8"),
        ("keyboard", "xx"),
        ("timezone", "../../etc/passwd"),
        ("timezone", "Asia/Nowhere"),
    ],
)
def test_invalid_values_are_reported_on_their_field(field: str, value: str) -> None:
    assert field in errors_for(**{field: value})


@pytest.mark.parametrize(
    "changes",
    [
        {"full_name": "Nguyễn Văn Sen"},
        {"password": "mật khẩu có dấu và : dấu hai chấm"},
        {"hostname": "may-cua-sen-01"},
        {"filesystem": "btrfs"},
        {"keyboard": "jp"},
        {"username": "_sen-2"},
    ],
)
def test_reasonable_values_are_accepted(changes: dict) -> None:
    assert errors_for(**changes) == {}


def test_confirm_phrase_names_the_disk() -> None:
    assert confirm_phrase(demo_disks()[0]) == "CAI SENOS nvme0n1"


def test_every_keyboard_has_a_console_keymap() -> None:
    assert all(len(layout) == 2 and console for layout, (_, console) in KEYBOARDS.items())
