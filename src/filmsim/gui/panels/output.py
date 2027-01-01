"""Output inspector: scan or print."""

from __future__ import annotations

import copy

from PySide6.QtWidgets import (
    QButtonGroup,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...presets.groups import is_paper
from ...presets.templates import DEFAULT_PRINT, DEFAULT_SCAN
from ...schema.models import MaskManual, Output, Print, Scan
from .. import theme
from ..document import Document
from ..widgets.form import ModelForm
from .common import RefCombo, refresh_tree, scrolled
from .stock import ModeSwitch, StockPanel

PAGE_SETTINGS, PAGE_PAPER = range(2)


class OutputPanel(QWidget):
    """The settings, and for a print a second page with the paper's layers."""

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.pages = QTabWidget()
        self.pages.setDocumentMode(True)
        outer.addWidget(self.pages)
        self.settings_page = QWidget()
        lay = QVBoxLayout(self.settings_page)
        self.ref = RefCombo(doc, "session", ("output",), "output", "Output")
        lay.addWidget(self.ref)
        self.note = QLabel()
        self.note.setStyleSheet(theme.QUIET)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        lay.addWidget(ModelForm(doc, "output", Output, (), include=("group",)))
        row = QHBoxLayout()
        self.scan_rb = QRadioButton("Scan")
        self.print_rb = QRadioButton("Print")
        g = QButtonGroup(self)
        g.addButton(self.scan_rb)
        g.addButton(self.print_rb)
        self.scan_rb.toggled.connect(lambda on: on and self._set_mode("scan"))
        self.print_rb.toggled.connect(lambda on: on and self._set_mode("print"))
        row.addWidget(QLabel("Mode"))
        row.addWidget(self.scan_rb)
        row.addWidget(self.print_rb)
        row.addStretch(1)
        lay.addLayout(row)
        doc.register("output", ("mode",), self.scan_rb)

        self.scan_box = QGroupBox("Scan")
        sl = QVBoxLayout(self.scan_box)
        sl.addWidget(ModelForm(doc, "output", Scan, ("scan",), exclude=("mask_removal",)))
        self.mask_switch = ModeSwitch(doc, "output", ("scan", "mask_removal"), "mask removal", {
            "auto": lambda: {"mode": "auto"},
            "manual": lambda: {"mode": "manual", "base_rgb": [0.8, 0.5, 0.3]},
        })
        sl.addWidget(self.mask_switch)
        self.mask_manual = ModelForm(doc, "output", MaskManual, ("scan", "mask_removal"), exclude=("mode",))
        sl.addWidget(self.mask_manual)
        lay.addWidget(self.scan_box)
        doc.register("output", ("scan",), self.scan_box)

        self.print_box = QGroupBox("Print")
        pl = QVBoxLayout(self.print_box)
        pl.addWidget(RefCombo(doc, "output", ("print", "paper_stock"), "stock", "paper stock",
                              accept=lambda e: is_paper(doc.library, e.id)))
        pl.addWidget(RefCombo(doc, "output", ("print", "paper_development"), "development", "paper development"))
        pl.addWidget(ModelForm(doc, "output", Print, ("print",), exclude=("paper_stock", "paper_development")))
        lay.addWidget(self.print_box)
        doc.register("output", ("print",), self.print_box)
        lay.addStretch(1)
        self.pages.addTab(scrolled(self.settings_page), "Settings")
        self.paper_panel = StockPanel(doc, "paper_stock")
        self.pages.addTab(self.paper_panel, "Paper layers")
        self.pages.currentChanged.connect(self._page_changed)
        self._show_pages(False)

    def _show_pages(self, is_print: bool) -> None:
        """A scan has no paper: only the settings, without tabs."""
        if not is_print:
            self.pages.setCurrentIndex(PAGE_SETTINGS)
        self.pages.setTabVisible(PAGE_PAPER, is_print)
        self.pages.tabBar().setVisible(is_print)

    def _page_changed(self, page: int) -> None:
        if page == PAGE_PAPER:
            self.paper_panel.refresh()

    def _set_mode(self, mode: str) -> None:
        t = self.doc.target("output")
        if t is None or t.get(("mode",)) == mode:
            return
        stock = self.doc.sres.parts.get("stock")
        bw = self.doc.library.get("print-bw-multigrade") if stock is not None and str(stock.data.get("process_type")).startswith("bw") else None
        default_print = bw.data["print"] if bw is not None else DEFAULT_PRINT
        cur_scan, cur_print = t.get(("scan",)), t.get(("print",))

        def fn(local, parent, resolved):
            local["mode"] = mode
            if mode == "print":
                local["print"] = copy.deepcopy(cur_print) if isinstance(cur_print, dict) else copy.deepcopy(default_print)
                local["scan"] = None
            else:
                local["scan"] = copy.deepcopy(cur_scan) if isinstance(cur_scan, dict) else copy.deepcopy(DEFAULT_SCAN)
                local["print"] = None

        t.apply(f"Output mode > {mode}", fn)

    def refresh(self) -> None:
        t = self.doc.target("output")
        for w in (self.scan_box, self.print_box, self.scan_rb, self.print_rb):
            w.setEnabled(t is not None)
        if t is None:
            self.note.setText("No valid output preset")
            self._show_pages(False)
            refresh_tree(self.ref)
            return
        self.note.setText(t.note)
        mode = t.get(("mode",))
        for rb, m in ((self.scan_rb, "scan"), (self.print_rb, "print")):
            rb.blockSignals(True)
            rb.setChecked(mode == m)
            rb.blockSignals(False)
        self.scan_box.setVisible(isinstance(t.get(("scan",)), dict))
        self.print_box.setVisible(isinstance(t.get(("print",)), dict))
        self.mask_switch.refresh()
        self.mask_manual.setVisible(self.mask_switch.mode() == "manual")
        refresh_tree(self.settings_page)
        self._show_pages(mode == "print")
        if self.pages.currentIndex() == PAGE_PAPER:
            self.paper_panel.refresh()
