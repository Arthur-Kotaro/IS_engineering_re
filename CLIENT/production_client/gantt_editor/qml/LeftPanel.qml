import QtQuick 6.0
import QtQuick.Controls 6.0
import "utils/RowBuilder.js" as RowBuilder
import GanttEditor 1.0

Rectangle
{
    id: root
    color: "#fafafa"
    border.color: "#cccccc"
    border.width: 1

    property int rowHeight: 40
    property var flickableRight: null

    readonly property bool isPure: projectController ? projectController.isPure : false
    readonly property bool canEdit: projectController ? projectController.canEdit : false

    readonly property bool isLocalMode:
    {
        return projectController && projectController.projectData && projectController.projectData.graphKind === 1
    }

    readonly property real gridContentHeight:
    {
        if (typeof mainWindow !== "undefined" && mainWindow
            && mainWindow.hasGridArea && mainWindow.hasGridArea())
            return mainWindow.gridArea.contentHeight
        return 0
    }

    readonly property int topBlockHeight: rowHeight * (isLocalMode ? 4 : 5)

    // Сигналы для reorder: onReleased в делегате может выполняться на
    // уничтоженном объекте (ListView пересоздаёт делегаты), и прямой
    // доступ к projectController даёт ReferenceError. Root жив всегда.
    signal requestTaskReorder(string tid, int idx, string gid)
    signal requestGroupReorder(string gid, int idx)

    onRequestTaskReorder: function(tid, idx, gid) {
        if (typeof projectController !== "undefined" && projectController) {
            projectController.projectData.taskModel.reorderTask(tid, idx)
            projectController.reorderTaskOnServer(tid, idx, gid)
        }
    }
    onRequestGroupReorder: function(gid, idx) {
        if (typeof projectController !== "undefined" && projectController) {
            projectController.projectData.groupModel.reorderGroup(gid, idx)
            projectController.reorderGroupOnServer(gid, idx)
        }
    }

    Column
    {
        anchors.fill: parent
        spacing: 0

        // ===== Верхний блок =====
        Row
        {
            width: parent.width
            height: topBlockHeight

            Rectangle
            {
                width: parent.width - 100
                height: parent.height
                color: "#f0f0f0"
                border.color: "#cccccc"
                border.width: 1
                Column
                {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 5
                    Text { text: root.isLocalMode ? "Название задачи:" : "Название проекта:"; font.bold: true; font.pixelSize: 14; color: "#555555" }
                    Text
                    {
                        text: (projectController && projectController.projectData) ? projectController.projectData.projectName : ""
                        font.pixelSize: 22
                        font.bold: true
                        wrapMode: Text.WordWrap
                        width: parent.width
                        color: "#222222"
                    }
                }
            }

            Rectangle
            {
                width: 100
                height: parent.height
                color: "#e8e8e8"
                border.color: "#cccccc"
                border.width: 1
                Column
                {
                    anchors.fill: parent
                    Rectangle { width: parent.width; height: rowHeight; border.color: "#cccccc"; border.width: 1; Text { text: "Год"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 12 } }
                    Rectangle { width: parent.width; height: rowHeight; border.color: "#cccccc"; border.width: 1; Text { text: "Месяц"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 10 } }
                    Rectangle { width: parent.width; height: rowHeight; border.color: "#cccccc"; border.width: 1; Text { text: "Неделя"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 10 } }
                    Rectangle { width: parent.width; height: rowHeight; border.color: "#cccccc"; border.width: 1; Text { text: "День"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 12 } }
                    Rectangle
                    {
                        width: parent.width
                        height: root.isLocalMode ? 0 : rowHeight
                        border.color: "#cccccc"
                        border.width: 1
                        visible: root.isLocalMode ? false : true
                        Text { text: "Веха"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 12 }
                    }
                }
            }
        }

        // ===== Шапка колонок =====
        Rectangle
        {
            width: parent.width
            height: rowHeight
            color: "#e8e8e8"
            border.color: "#cccccc"
            border.width: 1
            Row
            {
                anchors.fill: parent
                Rectangle
                {
                    width: parent.width - 265
                    height: parent.height
                    border.color: "#cccccc"
                    border.width: 1
                    Row
                    {
                        anchors.fill: parent
                        Rectangle { width: parent.width * 0.64; height: parent.height; border.color: "#cccccc"; border.width: 1; Text { text: "Название"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 11 } }
                        Rectangle { width: parent.width * 0.36; height: parent.height; border.color: "#cccccc"; border.width: 1; Text { text: "Ответственный"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 10 } }
                    }
                }
                Rectangle { width: 65; height: parent.height; border.color: "#cccccc"; border.width: 1; Text { text: "Вид"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 11 } }
                Rectangle { width: 100; height: parent.height; border.color: "#cccccc"; border.width: 1; Text { text: "Дата начала"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 10 } }
                Rectangle { width: 100; height: parent.height; border.color: "#cccccc"; border.width: 1; Text { text: "Дата завершения"; anchors.centerIn: parent; font.bold: true; font.pixelSize: 10 } }
            }
        }

        // ===== Список =====
        Item
        {
            id: tasksArea
            width: parent.width
            height: parent.height - 240

            Column
            {
                visible: root.isPure ? true : false
                width: parent.width
                Repeater
                {
                    model: 5
                    Rectangle { width: parent.width; height: root.rowHeight; color: "transparent"; border.color: "#eeeeee"; border.width: 1 }
                }
            }

            LocalTaskList
            {
                visible: (root.isLocalMode && !root.isPure) ? true : false
                width: parent.width
                height: parent.height
                flickableRight: root.flickableRight
            }

            ListView
            {
                id: flatListView
                visible: (root.isLocalMode === false && root.isPure === false) ? true : false
                width: parent.width
                height: parent.height
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: false
                contentY: root.flickableRight ? root.flickableRight.contentY : 0

                property var flatModel: []

                function rebuildFlat()
                {
                    // Блокируем пересборку во время drag, иначе делегаты пересоздаются
                    // и onReleased не срабатывает.
                    if (DragState.isDragging) return
                    if (!projectController || !projectController.projectData)
                    {
                        flatModel = []
                        return
                    }
                    var gm = projectController.projectData.groupModel
                    var tm = projectController.projectData.taskModel
                    var mode = projectController.settingsManager ? projectController.settingsManager.viewMode : 0
                    var out = []
                    for (var gi = 0; gi < gm.rowCount(); gi++)
                    {
                        var gid = gm.getGroupId(gi)
                        var gname = gm.getGroupName(gi)
                        var expanded = gm.isExpanded(gi)
                        out.push({ kind: "groupHeader", groupId: gid, groupName: gname, expanded: expanded, groupIndex: gi })
                        if (expanded)
                        {
                            var ids = tm.getTasksForGroup(gid)
                            var rows = RowBuilder.buildGroupRows(tm, ids, mode)
                            for (var ri = 0; ri < rows.length; ri++)
                            {
                                var r = rows[ri]
                                out.push({ kind: "taskRow", groupId: gid, row: r, taskIndex: r.taskOrdinal, taskRowPos: ri })
                            }
                        }
                    }
                    flatModel = out
                }

                function groupCount()
                {
                    return projectController && projectController.projectData
                           ? projectController.projectData.groupModel.rowCount() : 0
                }

                function groupRowInfo(gid)
                {
                    var headerIndex = -1
                    var count = 0
                    var groupIndex = -1
                    for (var i = 0; i < flatModel.length; i++)
                    {
                        if (flatModel[i].kind === "groupHeader" && flatModel[i].groupId === gid)
                        {
                            headerIndex = i
                            groupIndex = flatModel[i].groupIndex
                            count = 1
                            for (var j = i + 1; j < flatModel.length; j++)
                            {
                                if (flatModel[j].kind === "taskRow" && flatModel[j].groupId === gid)
                                    count++
                                else
                                    break
                            }
                            break
                        }
                    }
                    return { headerIndex: headerIndex, count: count, groupIndex: groupIndex }
                }

                function taskGroupInfo(tid)
                {
                    for (var i = 0; i < flatModel.length; i++)
                    {
                        if (flatModel[i].kind === "taskRow" && flatModel[i].row && flatModel[i].row.taskId === tid)
                        {
                            var gid = flatModel[i].groupId
                            var info = groupRowInfo(gid)
                            return { headerIndex: info.headerIndex, taskIndex: flatModel[i].taskIndex, groupId: gid, groupTaskCount: info.count - 1 }
                        }
                    }
                    return null
                }

                function taskIndexAtY(gid, targetY, taskCount)
                {
                    if (taskCount <= 0) return 0
                    var headerIdx = -1
                    for (var i = 0; i < flatModel.length; i++)
                    {
                        if (flatModel[i].kind === "groupHeader" && flatModel[i].groupId === gid)
                        {
                            headerIdx = i
                            break
                        }
                    }
                    if (headerIdx < 0) return 0
                    var result = 0
                    for (var k = headerIdx + 1; k < flatModel.length; k++)
                    {
                        if (flatModel[k].kind !== "taskRow" || flatModel[k].groupId !== gid)
                            break
                        var rowMidY = (k * 40) + 20
                        if (targetY < rowMidY)
                        {
                            result = flatModel[k].taskIndex
                            return Math.max(0, Math.min(taskCount - 1, result))
                        }
                        result = flatModel[k].taskIndex + 1
                    }
                    return Math.max(0, Math.min(taskCount - 1, result))
                }

                Component.onCompleted: rebuildFlat()

                Connections
                {
                    target: projectController && projectController.projectData ? projectController.projectData.taskModel : null
                    function onCountChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onRowsInserted() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onRowsRemoved() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onDataChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onTaskDatesChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                }
                Connections
                {
                    target: projectController && projectController.projectData ? projectController.projectData.groupModel : null
                    function onDataChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onRowsInserted() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onRowsRemoved() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onGroupExpandedChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                }
                Connections
                {
                    target: projectController ? projectController.settingsManager : null
                    function onViewModeChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                }
                Connections
                {
                    target: projectController
                    function onProjectDataChanged() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                    function onProjectLoaded() { if (!DragState.isDragging) flatListView.rebuildFlat() }
                }

                move: Transition { NumberAnimation { properties: "y"; duration: 150; easing.type: Easing.OutCubic } }
                displaced: Transition { NumberAnimation { properties: "y"; duration: 150; easing.type: Easing.OutCubic } }
                add: Transition { NumberAnimation { properties: "y"; duration: 150 } }
                remove: Transition { NumberAnimation { properties: "y"; duration: 150 } }

                model: flatModel

                delegate: Item
                {
                    id: delegateRoot
                    width: flatListView.width
                    height: 40

                    property var md: (typeof modelData !== "undefined") ? modelData : null

                    function isValidDate(d) { return d !== undefined && d !== null && !isNaN(new Date(d).getTime()) }
                    function td() { return (md !== null && md.kind === "taskRow" && md.row) ? md.row.data : null }
                    function rk() { return (md !== null && md.kind === "taskRow" && md.row) ? md.row.rowKind : "target" }
                    function isDone() { return (md !== null && md.kind === "taskRow" && md.row) ? (md.row.isCompleted === true) : false }
                    function hasDates() { var d = td(); if (!d) return false; return (isValidDate(d.startDate) && isValidDate(d.endDate)) }
                    function isOverdue()
                    {
                        var d = td()
                        if (!d) return false
                        if (d.status === 1) return false
                        var e = d.endDate
                        if (!isValidDate(e)) return false
                        var today = new Date()
                        today.setHours(0, 0, 0, 0)
                        return new Date(e) < today
                    }
                    function titleText() { var d = td(); if (!d) return ""; return (d.localGraphState === 2 ? "🔗 " : "") + d.title }
                    function responsibleText() { var d = td(); if (!d) return ""; var r = d.responsible; return (!r || r === "" || r === "0") ? "—" : r }
                    function startDateText()
                    {
                        var d = td()
                        if (!d) return "—"
                        var v = (rk() === "forecast" && !isDone()) ? d.forecastStart : d.startDate
                        return isValidDate(v) ? Qt.formatDateTime(new Date(v), "dd.MM.yyyy") : "—"
                    }
                    function endDateText()
                    {
                        var d = td()
                        if (!d) return "—"
                        var v = (rk() === "forecast" && !isDone()) ? d.forecastEnd : d.endDate
                        return isValidDate(v) ? Qt.formatDateTime(new Date(v), "dd.MM.yyyy") : "—"
                    }
                    function viewLabelText()
                    {
                        if (rk() === "forecast") return "Прогноз"
                        if (isDone()) return "Факт"
                        if (!hasDates()) return "Драфт"
                        return "Цель"
                    }

                    y:
                    {
                        if (md === null) return index * 40
                        var baseY = index * 40
                        if (!DragState.isDragging) return baseY

                        if (DragState.isGroupDrag)
                        {
                            var myGid = ""
                            if (md.kind === "groupHeader") myGid = md.groupId
                            else if (md.kind === "taskRow") myGid = md.groupId
                            if (myGid === DragState.draggedGroupId)
                                return baseY + DragState.groupDragDelta
                            var shift = DragState.draggedGroupRowCount * 40
                            var myGroupIdx = -1
                            if (md.kind === "groupHeader") myGroupIdx = md.groupIndex
                            else
                            {
                                for (var k = 0; k < flatListView.flatModel.length; k++)
                                {
                                    if (flatListView.flatModel[k].kind === "groupHeader" && flatListView.flatModel[k].groupId === myGid)
                                    {
                                        myGroupIdx = flatListView.flatModel[k].groupIndex
                                        break
                                    }
                                }
                            }
                            var targetIdx = DragState.currentTargetIndex
                            var srcIdx = DragState.draggedGroupIndex
                            if (myGroupIdx < 0 || targetIdx < 0 || srcIdx < 0) return baseY
                            if (srcIdx < targetIdx)
                            {
                                if (myGroupIdx > srcIdx && myGroupIdx <= targetIdx) return baseY - shift
                            }
                            else if (srcIdx > targetIdx)
                            {
                                if (myGroupIdx >= targetIdx && myGroupIdx < srcIdx) return baseY + shift
                            }
                            return baseY
                        }

                        if (md.kind === "taskRow")
                        {
                            var tid = md.row ? md.row.taskId : ""
                            if (DragState.draggedTaskId === tid && DragState.ghostTaskY >= 0)
                                return DragState.ghostTaskY
                            if (DragState.draggedTaskId !== "" && md.groupId === DragState.draggedGroupId)
                            {
                                var src = DragState.draggedTaskIndex
                                var tgt = DragState.currentTargetIndex
                                var myIdx = md.taskIndex
                                if (src < 0 || tgt < 0) return baseY
                                if (src < tgt)
                                {
                                    if (myIdx > src && myIdx <= tgt) return baseY - 40
                                }
                                else if (src > tgt)
                                {
                                    if (myIdx >= tgt && myIdx < src) return baseY + 40
                                }
                            }
                        }
                        return baseY
                    }
                    Behavior on y { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }

                    // ---------- Заголовок группы ----------
                    Rectangle
                    {
                        visible: md ? (md.kind === "groupHeader") : false
                        width: parent.width
                        height: 40
                        color: (DragState.isGroupDrag && md !== null && DragState.draggedGroupId === md.groupId) ? "#cce5ff" : "#e0e0e0"
                        border.color: "#cccccc"
                        border.width: 1
                        opacity: (DragState.isGroupDrag && md !== null && DragState.draggedGroupId === md.groupId) ? 0.9 : 1.0

                        Row
                        {
                            anchors.fill: parent
                            anchors.leftMargin: 5
                            spacing: 5
                            Rectangle
                            {
                                width: 24
                                height: 24
                                color: "transparent"
                                anchors.verticalCenter: parent.verticalCenter
                                Text { text: (md !== null && md.expanded === true) ? "▼" : "▶"; anchors.centerIn: parent; font.pixelSize: 12 }
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: {
                                        if (projectController && projectController.projectData && md !== null)
                                            projectController.projectData.groupModel.setGroupExpanded(md.groupId, !md.expanded)
                                    }
                                }
                            }
                            Text {
                                text: (md !== null && md.groupName) ? md.groupName : ""
                                font.pixelSize: 14
                                font.bold: true
                                anchors.verticalCenter: parent.verticalCenter
                                width: parent.width - 30
                                elide: Text.ElideRight
                            }
                        }

                        // Alt + drag группы
                        MouseArea
                        {
                            anchors.fill: parent
                            acceptedButtons: Qt.LeftButton
                            property bool armed: false
                            property real startSceneY: 0
                            onPressed: function(mouse) {
                                if (md === null) { mouse.accepted = false; return }
                                if (mouse.modifiers & Qt.AltModifier)
                                {
                                    armed = true
                                    var info = flatListView.groupRowInfo(md.groupId)
                                    var dy = (delegateRoot !== null && delegateRoot !== undefined) ? delegateRoot.y : (index * 40)
                                    DragState.rowHeight = 40
                                    DragState.startGroupDrag(md.groupId, info.groupIndex, dy, info.count, info.headerIndex)
                                    startSceneY = mouse.scenePosition.y
                                    mouse.accepted = true
                                }
                                else
                                {
                                    mouse.accepted = false
                                }
                            }
                            onPositionChanged: function(mouse) {
                                if (!armed || md === null) return
                                var contentItem = flatListView.contentItem
                                if (!contentItem) return
                                var scenePt = mapToItem(contentItem, 0, mouse.y)
                                if (!scenePt) return
                                var desiredY = Math.max(0, scenePt.y - 20)
                                DragState.moveGroupDrag(desiredY)
                                var ghostTop = desiredY
                                var totalGroups = flatListView.groupCount()
                                var targetIdx = totalGroups - 1
                                var acc = 0
                                for (var i = 0; i < flatListView.flatModel.length; i++)
                                {
                                    if (flatListView.flatModel[i].kind === "groupHeader")
                                    {
                                        var gid = flatListView.flatModel[i].groupId
                                        var info2 = flatListView.groupRowInfo(gid)
                                        var groupH = info2.count * 40
                                        var groupMid = acc + groupH / 2
                                        if (ghostTop < groupMid)
                                        {
                                            targetIdx = flatListView.flatModel[i].groupIndex
                                            break
                                        }
                                        acc += groupH
                                    }
                                }
                                targetIdx = Math.max(0, Math.min(totalGroups - 1, targetIdx))
                                DragState.setGroupTargetIndex(targetIdx)
                            }
                            onReleased: function(mouse) {
                                if (!armed) { armed = false; return }
                                if (md === null) { armed = false; DragState.cancelDrag(); return }
                                var gid = md.groupId
                                var oldIdx = md.groupIndex
                                var idx = DragState.currentTargetIndex
                                DragState.finishDrag()
                                armed = false
                                mouse.accepted = true
                                if (idx >= 0 && idx !== oldIdx)
                                    root.requestGroupReorder(gid, idx)
                            }
                        }

                        // Правый клик — контекстное меню
                        MouseArea
                        {
                            anchors.fill: parent
                            acceptedButtons: Qt.RightButton
                            onClicked: function(mouse) {
                                if (mouse.button === Qt.RightButton && md !== null)
                                {
                                    groupContextMenu.groupId = md.groupId || ""
                                    groupContextMenu.groupName = md.groupName || ""
                                    groupContextMenu.popup()
                                }
                            }
                        }

                        GroupContextMenu
                        {
                            id: groupContextMenu
                            showGroupWizard: projectController ? !projectController.isLocalGraph : false
                            onAddTaskClicked: {
                                if (projectController && projectController.projectData && typeof mainWindow !== "undefined" && mainWindow && mainWindow.newTaskDialog && md !== null)
                                {
                                    mainWindow.newTaskDialog.openForGroup(md.groupId)
                                    flatListView.rebuildFlat()
                                }
                            }
                            onRenameClicked: if (md !== null) renameGroupDialog.openWithGroup(md.groupId, md.groupName)
                            onAddAboveClicked: addGroupAbove()
                            onAddBelowClicked: addGroupBelow()
                            onDeleteClicked: deleteGroup()
                        }
                    }

                    // ---------- Строка задачи ----------
                    Rectangle
                    {
                        id: taskRow
                        visible: md ? (md.kind === "taskRow") : false
                        width: parent.width
                        height: 40
                        color: (md !== null && md.row && DragState.draggedTaskId === md.row.taskId) ? "#cce5ff"
                               : (md !== null && md.row && DragState.hoveredTaskId === md.row.taskId) ? "#e0f0ff"
                               : "white"
                        border.color: "#eeeeee"
                        border.width: 1
                        opacity: (md !== null && md.row && DragState.draggedTaskId === md.row.taskId) ? 0.9 : 1.0

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 5
                            anchors.rightMargin: 5
                            spacing: 0
                            Rectangle {
                                width: parent.width - 265
                                height: parent.height
                                color: "transparent"
                                Row {
                                    anchors.fill: parent
                                    Rectangle {
                                        width: parent.width * 0.64
                                        height: parent.height
                                        color: "transparent"
                                        Text {
                                            text: delegateRoot.titleText()
                                            anchors.left: parent.left
                                            anchors.leftMargin: 10
                                            anchors.verticalCenter: parent.verticalCenter
                                            elide: Text.ElideRight
                                            width: parent.width - 20
                                            font.pixelSize: 12
                                            color: "#222222"
                                        }
                                    }
                                    Rectangle {
                                        width: parent.width * 0.36
                                        height: parent.height
                                        color: "transparent"
                                        Text {
                                            text: delegateRoot.responsibleText()
                                            anchors.left: parent.left
                                            anchors.leftMargin: 20
                                            anchors.verticalCenter: parent.verticalCenter
                                            elide: Text.ElideRight
                                            width: parent.width - 10
                                            font.pixelSize: 12
                                        }
                                    }
                                }
                            }
                            Rectangle {
                                width: 65
                                height: parent.height
                                color: "transparent"
                                Text { text: delegateRoot.viewLabelText(); anchors.left: parent.left; anchors.leftMargin: 10; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 12; color: "#444444" }
                            }
                            Rectangle {
                                width: 100
                                height: parent.height
                                color: "transparent"
                                Text {
                                    text: delegateRoot.startDateText()
                                    anchors.left: parent.left
                                    anchors.leftMargin: 30
                                    anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: 12
                                    color: delegateRoot.isOverdue() ? "#cc0000" : "#000000"
                                    font.bold: delegateRoot.isOverdue()
                                }
                            }
                            Rectangle {
                                width: 100
                                height: parent.height
                                color: "transparent"
                                Text {
                                    text: delegateRoot.endDateText()
                                    anchors.left: parent.left
                                    anchors.leftMargin: 30
                                    anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: 12
                                    color: delegateRoot.isOverdue() ? "#cc0000" : "#000000"
                                    font.bold: delegateRoot.isOverdue()
                                }
                            }
                        }

                        // Обычный клик / hover / двойной / ПКМ
                        MouseArea
                        {
                            id: rowMouseArea
                            anchors.fill: parent
                            hoverEnabled: true
                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                            cursorShape: Qt.ArrowCursor
                            onPositionChanged: {
                                if (md !== null && md.row)
                                    DragState.hoveredTaskId = md.row.taskId
                            }
                            onExited: {
                                if (md !== null && md.row && DragState.hoveredTaskId === md.row.taskId)
                                    DragState.hoveredTaskId = ""
                            }
                            onDoubleClicked: {
                                if (md !== null && md.row)
                                    DragState.requestCenterTask(md.row.taskId)
                            }
                            onClicked: function(mouse) {
                                if (mouse.button === Qt.RightButton && md !== null && md.row)
                                {
                                    taskContextMenu.taskId = md.row.taskId
                                    taskContextMenu.popup()
                                }
                            }
                        }

                        // Alt + drag задачи
                        MouseArea
                        {
                            anchors.fill: parent
                            acceptedButtons: Qt.LeftButton
                            property bool armed: false
                            property int groupHeaderRowIndex: -1
                            property int taskCountInGroup: 0
                            property string draggedTid: ""
                            property string draggedGid: ""
                            property int draggedOldIdx: -1
                            onPressed: function(mouse) {
                                if (!(mouse.modifiers & Qt.AltModifier)) { mouse.accepted = false; return }
                                if (md === null || !md.row) { mouse.accepted = false; return }
                                if (md.row.rowKind !== "target" || !md.row.taskId) { mouse.accepted = false; return }
                                armed = true
                                draggedTid = md.row.taskId
                                draggedGid = md.groupId
                                draggedOldIdx = md.taskIndex
                                var info = flatListView.taskGroupInfo(draggedTid)
                                if (!info) { armed = false; mouse.accepted = false; return }
                                groupHeaderRowIndex = info.headerIndex
                                taskCountInGroup = info.groupTaskCount
                                var topY = (info.headerIndex + 1) * 40
                                var botY = (info.headerIndex + 1 + info.groupTaskCount) * 40
                                DragState.rowHeight = 40
                                DragState.startTaskDrag(draggedTid, info.groupId, info.taskIndex, info.headerIndex, topY, botY)
                                DragState.ghostTaskY = (delegateRoot !== null && delegateRoot !== undefined) ? delegateRoot.y : (index * 40)
                                mouse.accepted = true
                            }
                            onPositionChanged: function(mouse) {
                                if (!armed || md === null) return
                                var contentItem = flatListView.contentItem
                                if (!contentItem) return
                                var scenePt = mapToItem(contentItem, 0, mouse.y)
                                if (!scenePt) return
                                var desiredY = scenePt.y - 20
                                var targetTaskIndex = flatListView.taskIndexAtY(draggedGid, desiredY, taskCountInGroup)
                                DragState.moveTaskDrag(desiredY, targetTaskIndex)
                            }
                            onReleased: function(mouse) {
                                if (!armed) { armed = false; return }
                                var idx = DragState.currentTargetIndex
                                var tid = draggedTid
                                var gid = draggedGid
                                var oldIdx = draggedOldIdx
                                DragState.finishDrag()
                                armed = false
                                mouse.accepted = true
                                if (idx >= 0 && idx !== oldIdx && tid !== "")
                                    root.requestTaskReorder(tid, idx, gid)
                            }
                        }

                        TaskContextMenu { id: taskContextMenu }
                    }
                }
            }

            MouseArea
            {
                anchors.fill: parent
                visible: (root.isPure && root.canEdit) ? true : false
                acceptedButtons: Qt.RightButton
                z: 50
                onClicked: function(mouse) {
                    if (mouse.button !== Qt.RightButton) return
                    leftPanelMenu.popup()
                }
            }

            Rectangle
            {
                id: bottomLine
                width: parent.width
                height: 3
                color: "#666666"
                z: 100
                visible: (root.gridContentHeight > 0 && y >= 0 && y <= tasksArea.height) ? true : false
                y: root.flickableRight ? (root.gridContentHeight - root.flickableRight.contentY) : root.gridContentHeight
            }
        }
    }

    Menu
    {
        id: leftPanelMenu
        MenuItem {
            text: "Создать группы по умолчанию"
            visible: (root.isPure && !root.isLocalMode) ? true : false
            onTriggered: { if (typeof mainWindow !== "undefined" && mainWindow && mainWindow.defaultGroupsDialog) mainWindow.defaultGroupsDialog.open() }
        }
        MenuItem {
            text: "Создать группу"
            visible: root.isLocalMode ? false : true
            onTriggered: { if (typeof mainWindow !== "undefined" && mainWindow && mainWindow.createGroupDialog) mainWindow.createGroupDialog.open() }
        }
        MenuItem {
            text: "Создать задачу"
            visible: root.canEdit ? true : false
            onTriggered: {
                if (typeof mainWindow !== "undefined" && mainWindow && mainWindow.newTaskDialog
                    && typeof projectController !== "undefined" && projectController)
                {
                    var gm = projectController.projectData.groupModel
                    var gid = gm.rowCount() > 0 ? gm.getGroupId(0) : "default"
                    mainWindow.newTaskDialog.openForGroup(gid)
                }
            }
        }
    }

    function addGroupAbove() {
        if (typeof mainWindow !== "undefined" && mainWindow && mainWindow.groupWizardDialog)
            mainWindow.groupWizardDialog.openWith("top", "")
    }
    function addGroupBelow() {
        if (typeof mainWindow !== "undefined" && mainWindow && mainWindow.groupWizardDialog)
            mainWindow.groupWizardDialog.openWith("bottom", "")
    }
    function deleteGroup() {
        if (typeof mainWindow !== "undefined" && mainWindow && mainWindow.toast)
            mainWindow.toast.show("Удаление группы доступно через контекстное меню")
    }
    RenameGroupDialog { id: renameGroupDialog }
}
