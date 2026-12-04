# ProgramListModel.py
from datetime import datetime

from PyQt6.QtCore import Qt, QAbstractListModel, QModelIndex, QVariant, pyqtProperty, pyqtSignal, pyqtSlot

from teachinlathe.conversational.model.operation_titles import operation_title
from teachinlathe.conversational.model.text_search import match_parts, matches
from teachinlathe.ui.tabs.conversational.qml_adapter import OperationRow
from teachinlathe.ui.tabs.programs.backplot import tool_source
from teachinlathe.ui.common.dataclass_list_model import DataclassListModel
from teachinlathe.core.date_utils import format_recent_datetime_string

class ProgramListModel(QAbstractListModel):
    """The conversational programs, those the search finds (all of them
    without one), in the order last sorted by. A row is a program shown;
    the programs themselves are found by identity."""

    ProgramNameRole = Qt.ItemDataRole.UserRole + 1
    CreatedDateRole = Qt.ItemDataRole.UserRole + 2
    LastEditDateRole = Qt.ItemDataRole.UserRole + 3
    ProgramOperationsRole = Qt.ItemDataRole.UserRole + 4
    ProgramIdRole = Qt.ItemDataRole.UserRole + 5
    ProgramNamePartsRole = Qt.ItemDataRole.UserRole + 6

    queryChanged = pyqtSignal()

    def __init__(self, programs=None):
        super().__init__()
        self._all = list(programs or [])
        self._query = ""
        self._programs = list(self._all)
        self._sort_field = ""
        self._sort_ascending = True

    # ── the search ──────────────────────────────────────────────────────────

    @pyqtProperty(str, notify=queryChanged)
    def query(self):
        """What the programs shown are searched by; empty, all are shown."""
        return self._query

    def setQuery(self, query):
        query = (query or "").strip()
        if query == self._query:
            return
        self._query = query
        found = self._found()
        if len(found) == len(self._programs) and all(a is b for a, b in zip(found, self._programs)):
            # the same programs (a letter more of the same name): only the
            # highlights change - the rows, and where the list is scrolled, stay
            if found:
                self.dataChanged.emit(self.index(0), self.index(len(found) - 1),
                                      [self.ProgramNamePartsRole, self.ProgramOperationsRole])
        else:
            self.beginResetModel()
            self._programs = found
            self.endResetModel()
        self.queryChanged.emit()

    def _found(self):
        return [program for program in self._all if self._is_found(program)]

    def _is_found(self, program):
        if not self._query:
            return True
        if matches(program.header.name, self._query):
            return True
        return any(matches(title, self._query) for _, title in self._operation_titles(program))

    # ── QAbstractListModel ──────────────────────────────────────────────────

    def rowCount(self, parent=QModelIndex()):
        return len(self._programs)

    def get(self, index):
        if 0 <= index < len(self._programs):
            return self._programs[index]
        return None

    def programs(self):
        """All the programs, those the search hides too."""
        return list(self._all)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return QVariant()
        program = self._programs[index.row()]
        if role == self.ProgramNameRole:
            return program.header.name
        if role == self.ProgramNamePartsRole:
            return match_parts(program.header.name, self._query)
        if role == self.ProgramIdRole:
            return program.id
        if role == self.CreatedDateRole:
            return format_recent_datetime_string(program.header.created_date)
        if role == self.LastEditDateRole:
            return format_recent_datetime_string(program.header.last_edit)
        if role == self.ProgramOperationsRole:
            return self._operation_badges(program)
        return QVariant()

    def roleNames(self):
        return {
            self.ProgramNameRole: b'programName',
            self.ProgramNamePartsRole: b'programNameParts',
            self.ProgramIdRole: b'programId',
            self.CreatedDateRole: b'createdDate',
            self.LastEditDateRole: b'lastEditDate',
            self.ProgramOperationsRole: b'programOperations',
        }

    # ── changes to the programs ─────────────────────────────────────────────

    def _row_of(self, program):
        return next((row for row, shown in enumerate(self._programs) if shown is program), -1)

    def replaceProgram(self, old, new):
        """``new`` in the place of ``old`` (the same object again, changed)."""
        at = next((i for i, existing in enumerate(self._all) if existing is old), -1)
        if at < 0:
            return
        self._all[at] = new
        row = self._row_of(old)
        if row >= 0 and self._is_found(new):
            self._programs[row] = new
            self.dataChanged.emit(self.index(row), self.index(row), list(self.roleNames()))
            return
        # in the search's programs now, or no longer
        self.beginResetModel()
        self._programs = self._found()
        self.endResetModel()

    def updateProgram(self, program):
        self.replaceProgram(program, program)

    def appendProgram(self, program):
        """Adds it where the sort has it; its row, -1 when the search hides it."""
        self._all.append(program)
        if self._sort_field:
            self._sort_all()
        found = self._found()
        row = next((i for i, shown in enumerate(found) if shown is program), -1)
        if row < 0:
            return -1
        self.beginInsertRows(QModelIndex(), row, row)
        self._programs = found
        self.endInsertRows()
        return row

    def removeProgramAt(self, row):
        if not (0 <= row < len(self._programs)):
            return False
        program = self._programs[row]
        self.beginRemoveRows(QModelIndex(), row, row)
        self._programs.pop(row)
        self._all = [existing for existing in self._all if existing is not program]
        self.endRemoveRows()
        return True

    # ── the order ───────────────────────────────────────────────────────────

    def _sort_key(self, program, field):
        header = getattr(program, "header", None)
        if header is None:
            return datetime.min
        raw_value = getattr(header, field, "") or ""
        try:
            return datetime.strptime(str(raw_value), "%Y-%m-%d %H:%M:%S")
        except Exception:
            return datetime.min

    def _sort_all(self):
        self._all.sort(key=lambda program: self._sort_key(program, self._sort_field),
                       reverse=not self._sort_ascending)

    @pyqtSlot(str, bool)
    def sortPrograms(self, field, ascending):
        if field not in ("created_date", "last_edit"):
            return
        self.layoutAboutToBeChanged.emit()
        self._sort_field = field
        self._sort_ascending = ascending
        self._sort_all()
        self._programs = self._found()
        self.layoutChanged.emit()

    # ── the operations' badges ──────────────────────────────────────────────

    def _operation_titles(self, program):
        """(generates G-code, title) for each of its operations, in order."""
        return [(bool(getattr(op, "generate_gcode", False)), operation_title(op, program, tool_source))
                for op in (getattr(program, "operations", []) or [])]

    def _operation_badges(self, program):
        """Its operations' badges, ``{enabled, title, parts}`` each: those the
        search finds first, highlighted (``parts``, see match_parts), so that
        they are among the badges the cell has room for."""
        badges = [{"enabled": enabled, "title": title, "parts": match_parts(title, self._query)}
                  for enabled, title in self._operation_titles(program)]
        if self._query:
            badges.sort(key=lambda badge: not any(part["match"] for part in badge["parts"]))
        return badges


class OperationListModel(DataclassListModel):
    """The open program's operations as the editor lists them, an
    OperationRow each, in order: a row's index is its operation's."""

    def __init__(self, parent=None):
        super().__init__(OperationRow, parent)
