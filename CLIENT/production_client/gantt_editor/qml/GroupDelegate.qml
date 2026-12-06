import QtQuick 6.0
import QtQuick.Controls 6.0
import "utils/RowBuilder.js" as RowBuilder
import GanttEditor 1.0

// Плоский список строк группы: [groupHeader, taskRow, taskRow, ...].
// Анимация через ListView move/displaced + Behavior on y (фантом ghostY).
// Alt+drag — задачи (в пределах группы) и группы (по всему МГ).
Item
{
    id: root
    height: listView.contentHeight
    property string groupId: model.groupId
    property string groupName: model.groupName
    property bool expanded: model.expanded
    property var flickableRight: null

    property var rowsModel: []          // flat: [{kind, ...}]
    property int taskCount: 0           // кол-во задач в группе (без header)

    function currentViewMode()
    {
        return projectController && projectController.settingsManager
               ? projectController.settingsManager.viewMode : 0
    }

    function refreshFlatModel()
    {
        if (!projectController || !projectController.projectData || !groupId)
        {
            rowsModel = []
            listView.model = []
            return
        }
        var mode = currentViewMode()
        var taskIds = projectController.projectData.taskModel.getTasksForGroup(groupId)
        var rows = RowBuilder.buildGroupRows(projectController.projectData.taskModel, taskIds, mode)

        var flat = []
        flat.push({ kind: "groupHeader", groupId: groupId, groupName: groupName })
        if (expanded) {
            for (var i = 0; i < rows.length; i++)
                flat.push({ kind: "taskRow", row: rows[i] })
        }
        rowsModel = flat
        taskCount = rows.length
        listView.model = flat
    }

    function targetIndexInGroup(taskId)
    {
        if (!projectController || !projectController.projectData) return -1
        var taskIds = projectController.projectData.taskModel.getTasksForGroup(groupId)
        return taskIds.indexOf(taskId)
    }

    // Индекс строки в плоском списке (для задачи) с учётом header.
    function flatIndexForTask(taskId)
    {
        for (var i = 0; i < rowsModel.length; i++) {
            if (rowsModel[i].kind === "taskRow" && rowsModel[i].row && rowsModel[i].row.taskId === taskId)
                return i
        }
        return -1
    }

    Component.onCompleted: refreshFlatModel()

    Connections
    {
        target: projectController && projectController.projectData ? projectController.projectData.taskModel : null
        function onCountChanged() { refreshFlatModel() }
        function onRowsInserted() { refreshFlatModel() }
        function onRowsRemoved() { refreshFlatModel() }
        function onDataChanged() { refreshFlatModel() }
    }

    Connections
    {
        target: projectController && projectController.projectData ? projectController.projectData.groupModel : null
        function onDataChanged() { refreshFlatModel() }
        function onGroupExpandedChanged(changedGroupId)
        {
            if (changedGroupId === groupId) refreshFlatModel()
        }
        function onRowsInserted() { refreshFlatModel() }
        function onRowsRemoved() { refreshFlatModel() }
    }

    Connections
    {
        target: projectController?.settingsManager
        function onViewModeChanged() { refreshFlatModel() }
    }

    // Ограничение границ группы для DragState (в координатах контента).
    // topY = 0 (header — 0-я строка), bottomY = кол-во строк * rowHeight.
    function updateGroupBounds()
    {
        if (!DragState) return
        DragState.groupTopY = 0
        DragState.groupBottomY = listView.contentHeight
    }

    ListView
    {
        id: listView
        anchors.fill: parent
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: false
        contentY: root.flickableRight ? root.flickableRight.contentY : 0

        move: Transition { NumberAnimation { properties: "y"; duration: 150; easing.type: Easing.OutCubic } }
        displaced: Transition { NumberAnimation { properties: "y"; duration: 150; easing.type: Easing.OutCubic } }
        add: Transition { NumberAnimation { properties: "y"; duration: 150 } }
        remove: Transition { NumberAnimation { properties: "y"; duration: 150 } }

        delegate: Item
        {
            id: delegateRoot
            width: listView.width
            height: 40

            // ----- ghost: во время drag рисуем «призрак» перетаскиваемой строки -----
            // Если это заголовок группы и DragState.isGroupDrag и draggedGroupId === groupId
            // — рисуем фантом-заголовок на ghostGroupY.
            // Если это строка задачи и DragState.draggedTaskId === row.taskId —
            // рисуем фантом-строку на ghostTaskY.
            // Соседи «расталкиваются»: y соседей сдвигается на ±rowHeight
            // в зависимости от currentTargetIndex.
            y:
            {
                var rowH = 40
                var baseY = index * rowH
                if (!DragState.isDragging) return baseY

                // Заголовок группы: если тащится группа — фантом на ghostGroupY
                if (modelData.kind === "groupHeader" && DragState.isGroupDrag) {
                    if (DragState.draggedGroupId === root.groupId)
                        return DragState.ghostGroupY >= 0 ? DragState.ghostGroupY : baseY
                    // Соседние группы сдвигаем, если их индекс >= targetIndex
                    if (DragState.currentTargetIndex >= 0) {
                        // индекс группы в общем списке не знаем — уступаем через displaced
                        // ListView, поэтому здесь не двигаем (иначе двойной сдвиг).
                        return baseY
                    }
                    return baseY
                }

                // Строка задачи
                if (modelData.kind === "taskRow") {
                    var tId = modelData.row ? modelData.row.taskId : ""
                    if (DragState.draggedTaskId === tId) {
                        // Перетаскиваемая — «плывёт» за курсором
                        if (DragState.ghostTaskY >= 0) {
                            // координата внутри группы: ghostY — это Y в контенте группы
                            return DragState.ghostTaskY
                        }
                        return baseY
                    }
                }
                return baseY
            }
            Behavior on y { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }

            // ---------- Заголовок группы ----------
            Rectangle
            {
                visible: modelData.kind === "groupHeader"
                width: parent.width; height: 40
                color: (DragState.isGroupDrag && DragState.draggedGroupId === root.groupId) ? "#cce5ff" : (groupDragArmed ? "#d0d0d0" : "#e0e0e0")
                border.color: "#cccccc"; border.width: 1
                opacity: (DragState.isGroupDrag && DragState.draggedGroupId === root.groupId) ? 0.85 : 1.0

                property bool groupDragArmed: false

                Row
                {
                    anchors.fill: parent
                    anchors.leftMargin: 5
                    spacing: 5
                    Rectangle
                    {
                        width: 24; height: 24; color: "transparent"; anchors.verticalCenter: parent.verticalCenter
                        Text { text: root.expanded ? "▼" : "▶"; anchors.centerIn: parent; font.pixelSize: 12 }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: if (projectController && projectController.projectData)
                                projectController.projectData.groupModel.setGroupExpanded(root.groupId, !root.expanded)
                        }
                    }
                    Text {
                        text: root.groupName; font.pixelSize: 14; font.bold: true
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 30; elide: Text.ElideRight
                    }
                }

                // Правый клик — контекстное меню
                MouseArea {
                    anchors.fill: parent; acceptedButtons: Qt.RightButton
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton) {
                            groupContextMenu.groupId = root.groupId
                            groupContextMenu.groupName = root.groupName
                            groupContextMenu.popup()
                        }
                    }
                }

                // Alt + drag группы (захват за всю шапку группы)
                MouseArea {
                    id: groupDragArea
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton
                    property bool armed: false
                    property real startContentY: 0
                    onPressed: function(mouse) {
                        if (mouse.modifiers & Qt.AltModifier) {
                            armed = true
                            delegateRoot.groupDragArmed = true
                            DragState.rowHeight = 40
                            DragState.startGroupDrag(root.groupId)
                            DragState.groupTopY = 0
                            DragState.groupBottomY = listView.contentHeight
                            // Начальная визуальная Y — Y строки в контенте
                            DragState.ghostGroupY = delegateRoot.y
                            startContentY = delegateRoot.y
                            mouse.accepted = true
                        } else mouse.accepted = false
                    }
                    onPositionChanged: function(mouse) {
                        if (!armed) return
                        var delta = mouse.y - 20  // 20 = половина rowHeight
                        var newY = Math.max(0, startContentY + delta)
                        // Определяем целевой индекс по Y в контенте.
                        // В общем списке МГ группы идут как заголовки — индекс группы
                        // определим в GridArea/LeftPanel через пересчёт. Здесь —
                        // передаём Y, целевой индекс выставит панель-хозяин (см. GridArea).
                        DragState.moveDrag(DragState.currentTargetIndex, newY)
                    }
                    onReleased: function(mouse) {
                        if (armed) {
                            // Финальный индекс для групп вычисляется в GridArea/LeftPanel
                            // (см. обработчик dragFinished). Если индекс не выставлен —
                            // отменяем без reorder.
                            DragState.finishDrag()
                        }
                        armed = false
                        delegateRoot.groupDragArmed = false
                        mouse.accepted = true
                    }
                }

                GroupContextMenu {
                    id: groupContextMenu
                    showGroupWizard: projectController && !projectController.isLocalGraph
                    onAddTaskClicked: {
                        if (projectController && projectController.projectData) {
                            mainWindow.newTaskDialog.openForGroup(root.groupId)
                            refreshFlatModel()
                        }
                    }
                    onRenameClicked: renameGroupDialog.openWithGroup(root.groupId, root.groupName)
                    onAddAboveClicked: addGroupAbove()
                    onAddBelowClicked: addGroupBelow()
                    onDeleteClicked: deleteGroup()
                }
            }

            // ---------- Строка задачи ----------
            Rectangle
            {
                id: taskRow
                visible: modelData.kind === "taskRow"
                width: parent.width; height: 40
                color: (DragState.draggedTaskId === taskId) ? "#cce5ff"
                       : (taskDragArmed ? "#e0f0ff" : "white")
                border.color: "#eeeeee"; border.width: 1
                opacity: (DragState.draggedTaskId === taskId) ? 0.9 : 1.0

                property var rowData: modelData.row
                property string taskId: modelData.row ? modelData.row.taskId : ""
                property string rowKind: modelData.row ? modelData.row.rowKind : "target"
                property var taskData: modelData.row ? modelData.row.data : null
                property bool taskDragArmed: false

                function isValidDate(d) { return d !== undefined && d !== null && !isNaN(new Date(d).getTime()) }
                function hasDates() { return taskData && isValidDate(taskData.startDate) && isValidDate(taskData.endDate) }
                function isOverdue() {
                    if (!taskData) return false
                    if (taskData.status === 1) return false
                    var e = taskData.endDate
                    if (!isValidDate(e)) return false
                    var today = new Date(); today.setHours(0,0,0,0)
                    return new Date(e) < today
                }
                function titleText() {
                    if (!taskData) return ""
                    var prefix = ""
                    if (taskData.localGraphState === 2) prefix = "🔗 "
                    return prefix + taskData.title
                }
                function responsibleText() {
                    if (!taskData) return ""
                    var r = taskData.responsible
                    if (!r || r === "" || r === "0") return "—"
                    return r
                }
                function startDateText() {
                    if (!taskData) return "—"
                    var d = (rowKind === "forecast" && !modelData.row.isCompleted) ? taskData.forecastStart : taskData.startDate
                    if (!isValidDate(d)) return "—"
                    return Qt.formatDateTime(new Date(d), "dd.MM.yyyy")
                }
                function endDateText() {
                    if (!taskData) return "—"
                    var d = (rowKind === "forecast" && !modelData.row.isCompleted) ? taskData.forecastEnd : taskData.endDate
                    if (!isValidDate(d)) return "—"
                    return Qt.formatDateTime(new Date(d), "dd.MM.yyyy")
                }
                function viewLabelText() {
                    if (rowKind === "forecast") return "Прогноз"
                    if (modelData.row && modelData.row.isCompleted) return "Факт"
                    if (!hasDates()) return "Драфт"
                    return "Цель"
                }

                Row {
                    anchors.fill: parent
                    anchors.leftMargin: 5; anchors.rightMargin: 5
                    spacing: 0

                    Rectangle {
                        width: parent.width - 265; height: parent.height; color: "transparent"
                        Row {
                            anchors.fill: parent
                            Rectangle {
                                width: parent.width * 0.64; height: parent.height; color: "transparent"
                                Text {
                                    text: titleText(); anchors.left: parent.left; anchors.leftMargin: 10
                                    anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight
                                    width: parent.width - 20; font.pixelSize: 12; color: "#222222"
                                }
                            }
                            Rectangle {
                                width: parent.width * 0.36; height: parent.height; color: "transparent"
                                Text {
                                    text: responsibleText(); anchors.left: parent.left; anchors.leftMargin: 20
                                    anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight
                                    width: parent.width - 10; font.pixelSize: 12
                                }
                            }
                        }
                    }
                    Rectangle {
                        width: 65; height: parent.height; color: "transparent"
                        Text { text: viewLabelText(); anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 12; color: "#444444" }
                    }
                    Rectangle {
                        width: 100; height: parent.height; color: "transparent"
                        Text {
                            text: startDateText(); anchors.left: parent.left; anchors.leftMargin: 30
                            anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 12
                            color: taskRow.isOverdue() ? "#cc0000" : "#000000"
                            font.bold: taskRow.isOverdue()
                        }
                    }
                    Rectangle {
                        width: 100; height: parent.height; color: "transparent"
                        Text {
                            text: endDateText(); anchors.left: parent.left; anchors.leftMargin: 30
                            anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 12
                            color: taskRow.isOverdue() ? "#cc0000" : "#000000"
                            font.bold: taskRow.isOverdue()
                        }
                    }
                }

                // Alt + drag задачи (только target-строки)
                MouseArea {
                    id: taskDragArea
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton
                    property bool armed: false
                    property real startContentY: 0
                    onPressed: function(mouse) {
                        if ((mouse.modifiers & Qt.AltModifier) && taskRow.rowKind === "target" && taskRow.taskId !== "") {
                            armed = true
                            taskRow.taskDragArmed = true
                            DragState.rowHeight = 40
                            DragState.startTaskDrag(taskRow.taskId, root.groupId)
                            // Верхняя граница — после header (одна строка), нижняя — конец списка
                            DragState.groupTopY = 40
                            DragState.groupBottomY = listView.contentHeight
                            DragState.ghostTaskY = delegateRoot.y
                            startContentY = delegateRoot.y
                            mouse.accepted = true
                        } else mouse.accepted = false
                    }
                    onPositionChanged: function(mouse) {
                        if (!armed) return
                        var delta = mouse.y - 20
                        var newY = Math.max(DragState.groupTopY, Math.min(DragState.groupBottomY - 40, startContentY + delta))
                        // Целевой индекс в пределах группы (без header):
                        // rowIndex = round(newY / 40) - 1 (header = 0)
                        var idx = Math.round(newY / 40) - 1
                        idx = Math.max(0, Math.min(taskCount - 1, idx))
                        DragState.moveDrag(idx, newY)
                    }
                    onReleased: function(mouse) {
                        if (armed) {
                            var idx = DragState.currentTargetIndex
                            var tid = taskRow.taskId
                            var gid = root.groupId
                            var oldIdx = root.targetIndexInGroup(tid)
                            DragState.finishDrag()
                            if (idx >= 0 && idx !== oldIdx) {
                                // Optimistic: модель + PUT
                                projectController.projectData.taskModel.reorderTask(tid, idx)
                                projectController.reorderTaskOnServer(tid, idx, gid)
                            }
                        }
                        armed = false
                        taskRow.taskDragArmed = false
                        mouse.accepted = true
                    }
                }

                // Обычный клик (hover, двойной → centerOnTask, правый → меню)
                MouseArea
                {
                    id: rowMouseArea
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    cursorShape: Qt.ArrowCursor
                    onPositionChanged: {
                        if (mainWindow && mainWindow.hasGridArea()) {
                            if (mainWindow.gridArea.hoveredTaskId !== taskId)
                                mainWindow.gridArea.hoveredTaskId = taskId
                        }
                    }
                    onExited: {
                        if (mainWindow && mainWindow.hasGridArea() && mainWindow.gridArea.hoveredTaskId === taskId)
                            mainWindow.gridArea.hoveredTaskId = ""
                    }
                    onDoubleClicked: {
                        if (mainWindow && mainWindow.hasGridArea())
                            mainWindow.gridArea.centerOnTask(taskId)
                    }
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton && taskId) {
                            taskContextMenu.taskId = taskId
                            taskContextMenu.popup()
                        }
                    }
                }

                TaskContextMenu { id: taskContextMenu }
            }
        }
    }

    RenameGroupDialog { id: renameGroupDialog }

    function addGroupAbove() {
        if (mainWindow && mainWindow.groupWizardDialog)
            mainWindow.groupWizardDialog.openWith("top", root.groupId, root.groupName)
    }
    function addGroupBelow() {
        if (mainWindow && mainWindow.groupWizardDialog)
            mainWindow.groupWizardDialog.openWith("bottom", root.groupId, root.groupName)
    }
    function deleteGroup() {
        if (projectController && projectController.projectData) {
            var tasks = projectController.projectData.taskModel.getTasksForGroup(root.groupId)
            if (tasks.length > 0) {
                if (mainWindow && mainWindow.toast)
                    mainWindow.toast.show("Удаление групп содержащих задачи запрещено")
                return
            }
            projectController.deleteGroup(root.groupId)
        }
    }
}
