# File: main.py
# Purpose: Application entry point
# Encoding: UTF-8

import argparse
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from views.main_window import LawsuitWizard
from views.theme import apply_theme
from presenters.draft_presenter import DraftPresenter
from presenters.main_presenter import MainPresenter


def _resource_path(relative_path):
    """Get absolute path to a bundled resource (dev or PyInstaller)."""
    base = getattr(sys, "_MEIPASS", os.path.abspath(os.path.dirname(__file__)))
    return os.path.join(base, relative_path)


def _parse_args(argv):
    """Parse command-line arguments.

    The demo/test-data entry points are hidden by default in production. They
    are only enabled by an explicit ``--demo`` (or ``--dev``) launch argument.
    """
    parser = argparse.ArgumentParser(prog="civil-filing-assistant")
    parser.add_argument(
        "--demo",
        "--dev",
        dest="demo_mode",
        action="store_true",
        help="以演示模式启动，显示测试数据填充入口（仅用于开发与演示）。",
    )
    parser.add_argument(
        "--demo-loan-repayment",
        dest="demo_loan_repayment",
        action="store_true",
        help="配合 --demo 使用，让演示数据覆盖借贷部分还款路径。",
    )
    parser.add_argument(
        "--demo-labor-status",
        dest="demo_labor_status",
        choices=("not_applied", "non_final_award"),
        default=None,
        help="配合 --demo 使用，选择劳动争议演示场景的程序状态。",
    )
    parser.add_argument(
        "--self-test",
        dest="self_test",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--self-test-output",
        dest="self_test_output",
        default="",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(sys.argv[1:] if argv is None else argv)

    # Initialize the Qt Application
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)

    # Set the application window icon (shows in title bar and taskbar).
    icon_path = _resource_path("assets/app_icon.ico")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Use Fusion style for a cleaner look on Windows, then apply the app theme.
    app.setStyle("Fusion")
    apply_theme(app)

    if args.self_test:
        from utils.runtime_self_test import run_packaged_self_test

        output_path = args.self_test_output or os.path.join(
            os.environ.get("TEMP", "."), "cfa-self-test.json"
        )
        sys.exit(run_packaged_self_test(output_path))

    # Create View and Presenter
    wizard = LawsuitWizard(
        demo_mode=args.demo_mode,
        demo_loan_repayment=args.demo_loan_repayment,
        demo_labor_status=args.demo_labor_status,
    )
    presenter = MainPresenter(wizard)
    # Explicit, user-initiated draft actions (保存草稿 / 打开草稿). The draft
    # presenter keeps working after it swaps in a restored wizard.
    draft_presenter = DraftPresenter(wizard, presenter)

    # Show the Wizard
    wizard.show()

    # Execute the application
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
