"""Node ordering preferences and preview."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import STYLES
from ..diagram import (
    ORDER_MODES,
    EvidenceIndex,
    diagram_order_setting,
    ordered_records,
    ordered_samples,
)
from ..ui_components import resize_window
from core.utils import display_identifier, method_display_name


class NodeOrderingDialog(QDialog):
    """Arrange records/specimens without changing any scientific data.
    Custom order supports drag-and-drop inside the list plus Up/Down buttons.
    A new node not present in the saved custom list is appended automatically.
    """

    def __init__(self, parent, project):
        super().__init__(parent)
        self.project = project
        self.index = EvidenceIndex(project)
        self.setWindowTitle("Node ordering — Observations and Samples")
        resize_window(self, "node_ordering")
        outer = QVBoxLayout(self)
        hint = QLabel(
            "Control the vertical order of Observations and Samples in the diagram. "
            "For Custom, drag entries in the list (or use Move up / Move down). "
            "No evidence links or assessment results are changed."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(STYLES["order_help"])
        outer.addWidget(hint)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        self.combos, self.lists, self.labels, self.cache = {}, {}, {}, {}
        self.modes = {}
        self.seed_custom = {}
        for kind, title in (("records", "Observations"), ("samples", "Samples")):
            setting = diagram_order_setting(project, kind)
            self.cache[kind] = setting["custom"]
            self.modes[kind] = setting["mode"]
            tab = QWidget()
            lay = QVBoxLayout(tab)
            caption = QLabel(
                (
                    "Automatic: Group → Sample → Specimen.  By Group: Group → Sample."
                    if kind == "records"
                    else "Automatic: position near associated observations.  By Group: earliest linked Group."
                )
            )
            caption.setWordWrap(True)
            caption.setStyleSheet(STYLES["order_caption"])
            lay.addWidget(caption)
            controls = QHBoxLayout()
            controls.addWidget(QLabel("Ordering:"))
            mode_box = QComboBox()
            for key, label in ORDER_MODES:
                mode_box.addItem(label, key)
            mode_box.setCurrentIndex(max(0, mode_box.findData(setting["mode"])))
            controls.addWidget(mode_box, 1)
            lay.addLayout(controls)
            listbox = QListWidget()
            listbox.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            listbox.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
            listbox.setDefaultDropAction(Qt.DropAction.MoveAction)
            listbox.setAlternatingRowColors(True)
            listbox.setSpacing(2)
            lay.addWidget(listbox, 1)
            buttons = QHBoxLayout()
            up = QPushButton("Move up")
            down = QPushButton("Move down")
            up.clicked.connect(lambda checked=False, k=kind: self.move_selected(k, -1))
            down.clicked.connect(lambda checked=False, k=kind: self.move_selected(k, 1))
            buttons.addWidget(up)
            buttons.addWidget(down)
            buttons.addStretch()
            lay.addLayout(buttons)
            self.combos[kind] = mode_box
            self.lists[kind] = listbox
            self.labels[kind] = (up, down)
            self.tabs.addTab(tab, f"{title} ({len(self.index.records if kind == 'records' else self.index.samples)})")
            self.populate(kind)
            mode_box.currentIndexChanged.connect(lambda _, k=kind: self.switch_mode(k))
        bottom = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bottom.accepted.connect(self.commit)
        bottom.rejected.connect(self.reject)
        outer.addWidget(bottom)

    def list_ids(self, kind):
        lst = self.lists[kind]
        return [lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(lst.count())]

    def desired_order(self, kind, mode):
        if kind == "records":
            return ordered_records(self.project, self.index, mode, self.cache[kind])
        # A preview of the sample automatic order must use the selected
        # observation ordering (as opposed to the default observation ordering).
        record_mode = self.modes["records"]
        # Use the live list when Records is being rearranged in Custom mode.
        # This also updates the Samples automatic-order preview correctly.
        recs = self.list_ids("records") if record_mode == "custom" else self.desired_order("records", record_mode)
        return ordered_samples(self.project, self.index, mode=mode, custom=self.cache[kind], record_ids=recs)

    def populate(self, kind):
        mode = self.modes[kind]
        lst = self.lists[kind]
        lst.clear()
        for ident in self.desired_order(kind, mode):
            if kind == "records":
                record = self.index.records[ident]
                group = self.index.groups[record["group_id"]]
                sample = self.index.samples[record["sample_id"]]
                specimen = self.index.specimens[record["specimen_id"]]
                result = str(record.get("result", "")).strip()
                if len(result) > 65:
                    result = result[:62].rstrip() + "..."
                line = (
                    f"{display_identifier(group)}  ·  {display_identifier(sample)}  ·  "
                    f"{display_identifier(specimen)}  ·  "
                    f"{method_display_name(record.get('method'), record.get('method_abbreviation'))}"
                    + (f"  ·  {result}" if result else "")
                )
            else:
                sample = self.index.samples[ident]
                n = len(self.index.by_sample.get(ident, ()))
                line = f"{display_identifier(sample)}  ·  {sample.get('material', '')}  ·  {n} observation(s)"
            item = QListWidgetItem(line)
            item.setData(Qt.ItemDataRole.UserRole, ident)
            lst.addItem(item)
        custom = mode == "custom"
        lst.setDragEnabled(custom)
        lst.setAcceptDrops(custom)
        for button in self.labels[kind]:
            button.setEnabled(custom)

    def switch_mode(self, kind):
        if self.modes[kind] == "custom":
            self.cache[kind] = self.list_ids(kind)
        self.modes[kind] = self.combos[kind].currentData()
        if self.modes[kind] == "custom" and not self.cache[kind]:
            # Start a fresh custom layout from the currently displayed order.
            current = self.list_ids(kind)
            if current:
                self.cache[kind] = current
        self.populate(kind)
        # Auto sample ordering depends on observation ordering, so update its
        # preview whenever record mode changes, except while editing Custom.
        if kind == "records" and "samples" in self.lists and self.modes.get("samples") == "automatic":
            self.populate("samples")

    def move_selected(self, kind, step):
        if self.modes[kind] != "custom":
            return
        lst = self.lists[kind]
        row = lst.currentRow()
        dest = row + step
        if row < 0 or not 0 <= dest < lst.count():
            return
        item = lst.takeItem(row)
        lst.insertItem(dest, item)
        lst.setCurrentRow(dest)

    def commit(self):
        node_order = self.project["metadata"].setdefault("diagram_order", {})
        for kind in ("records", "samples"):
            if self.modes[kind] == "custom":
                self.cache[kind] = self.list_ids(kind)
            node_order[kind] = {"mode": self.modes[kind], "custom": list(self.cache[kind])}
        self.accept()
