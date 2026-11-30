import QtQuick 6.0
import QtQuick.Controls 6.0
import QtQuick.Window 6.0
import GanttEditor 1.0

ApplicationWindow
{
    id: mainWindow
    width: 1900
    height: 750
    minimumWidth: 1900
    minimumHeight: 750
    visible: true
    title: "Локальный график: " + (projectController.projectData ? projectController.projectData.projectName : "")

    property string taskId: argTaskId
    property string busUrl: argBusUrl

    property bool inEditMode: true
    property int leftPanelWidth: 525

    function hasGridArea() { return typeof mainWindow.gridArea !== "undefined" && mainWindow.gridArea !== null; }

    property alias gridArea: gridArea
    property alias leftPanel: leftPanel
    property alias calendarHeader: calendarHeader
    property alias cascadeDialog: cascadeDialog
    property alias listDialog: listDialog
    property alias newTaskDialog: newTaskDialog
    property alias editTaskDialog: editTaskDialog
    property alias editForecastDatesDialog: editForecastDatesDialog
    property alias responsibleDialog: responsibleDialog
    property alias commentDialog: commentDialog
    property alias setProgressDialog: setProgressDialog
    property alias completeTaskDialog: completeTaskDialog
    property alias dependencyDialog: dependencyDialog
    property alias detachLocalGraphDialog: detachLocalGraphDialog
    property alias localGraphExistsDialog: localGraphExistsDialog
    property alias confirmRemoveTaskDialog: confirmRemoveTaskDialog
    property alias renameTaskDialog: renameTaskDialog
    property alias renameGroupDialog: renameGroupDialog
    property alias settingsDialog: settingsDialog
    property alias aboutDialog: aboutDialog
    property alias helpDialog: helpDialog
    property alias exportDialog: exportDialog
    property alias taskContextMenu: taskContextMenu
    property alias taskDetailsDialog: taskDetailsDialog
    property alias cascadeUpdateDialog: cascadeUpdateDialog
    property alias completeLocalGraphDialog: completeLocalGraphDialog

    Component.onCompleted: {
        console.log("[LGWindow] onCompleted:",
                    " gridArea.width=", gridArea ? gridArea.width : -1,
                    " gridArea.height=", gridArea ? gridArea.height : -1,
                    " calendarHeader.contentWidth=", calendarHeader ? calendarHeader.contentWidth : -1,
                    " calendarHeader.height=", calendarHeader ? calendarHeader.height : -1)
        if (mainWindow.hasGridArea()) mainWindow.gridArea.updateData()
        if (calendarHeader) calendarHeader.refresh()
    }

    AppToolBar { id: appToolBar; anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right }

    Item
    {
        id: contentArea
        anchors.top: appToolBar.bottom
        anchors.bottom: infoPanel.top
        anchors.left: parent.left
        anchors.right: parent.right

        Row
        {
            visible: inEditMode
            anchors.fill: parent
            spacing: 0

            LeftPanel
            {
                flickableRight: flickableRight
                id: leftPanel
                width: leftPanelWidth
                height: parent.height
            }

            Rectangle
            {
                id: splitter
                width: 6
                height: parent.height
                color: "#888888"
                MouseArea
                {
                    anchors.fill: parent
                    anchors.leftMargin: -4
                    anchors.rightMargin: -4
                    cursorShape: Qt.SizeHorCursor
                    drag.target: splitter
                    drag.axis: Drag.XAxis
                    drag.minimumX: 525
                    drag.maximumX: 800
                    onPositionChanged: { if (drag.active) leftPanelWidth = splitter.x }
                }
            }

            Rectangle
            {
                width: parent.width - leftPanelWidth - 6
                height: parent.height
                color: "white"
                clip: true

                CalendarHeader
                {
                    id: calendarHeader
                    x: -flickableRight.contentX
                    width: calendarHeader.contentWidth
                    
                    // ИСПРАВЛЕНО: CalendarHeader берёт данные из GridArea (единый источник правды)
                    displayStart: gridArea.displayStart
                    displayEnd: gridArea.displayEnd
                    dayWidth: gridArea.dayWidth
                }

                Flickable
                {
                    id: flickableRight
                    anchors.top: calendarHeader.bottom
                    anchors.bottom: parent.bottom
                    anchors.left: parent.left
                    anchors.right: parent.right
                    contentWidth: gridArea.width
                    contentHeight: gridArea.height
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AlwaysOn }
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AlwaysOn }

                    GridArea
                    {
                        id: gridArea
                        externalFlickable: flickableRight
                        width: calendarHeader.contentWidth
                        taskContextMenu: taskContextMenu
                    }
                }
            }
        }
    }

    InfoPanel { id: infoPanel; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right }

    MouseArea
    {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        z: 100
        onWheel: function(wheel)
        {
            var flick = flickableRight
            if (!flick) return
            if (wheel.modifiers & Qt.ControlModifier) {
                if (wheel.angleDelta.y > 0) projectController.settingsManager.setZoomLevel(0)
                else projectController.settingsManager.setZoomLevel(1)
                wheel.accepted = true
                return
            }
            if (wheel.modifiers & Qt.ShiftModifier) flick.contentX = Math.max(0, Math.min(flick.contentX - wheel.angleDelta.y, flick.contentWidth - flick.width))
            else flick.contentY = Math.max(0, Math.min(flick.contentY - wheel.angleDelta.y, flick.contentHeight - flick.height))
            wheel.accepted = true
        }
    }

    TaskContextMenu { id: taskContextMenu }
    CascadeDialog { id: cascadeDialog }
    ListDialog { id: listDialog }
    NewTaskDialog { id: newTaskDialog }
    EditTaskDialog { id: editTaskDialog }
    EditForecastDatesDialog { id: editForecastDatesDialog }
    ResponsibleDialog { id: responsibleDialog }
    CommentDialog { id: commentDialog }
    SetProgressDialog { id: setProgressDialog }
    CompleteTaskDialog { id: completeTaskDialog; toastRef: toast }
    DependencyDialog { id: dependencyDialog }
    DetachLocalGraphDialog { id: detachLocalGraphDialog }
    LocalGraphExistsDialog { id: localGraphExistsDialog }
    ConfirmRemoveTaskDialog { id: confirmRemoveTaskDialog }
    RenameTaskDialog { id: renameTaskDialog }
    RenameGroupDialog { id: renameGroupDialog }
    SettingsDialog { id: settingsDialog }
    AboutDialog { id: aboutDialog }
    HelpDialog { id: helpDialog }
    ExportDialog { id: exportDialog }
    TaskDetailsDialog { id: taskDetailsDialog }
    CascadeUpdateDialog { id: cascadeUpdateDialog }
    CompleteLocalGraphDialog { id: completeLocalGraphDialog }

    Rectangle {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 60
        width: Math.min(parent.width - 40, toastText.implicitWidth + 40)
        height: toastText.implicitHeight + 24
        color: "#d32f2f"
        radius: 6
        opacity: 0
        visible: opacity > 0
        z: 200
        Text { id: toastText; anchors.centerIn: parent; color: "white"; font.pixelSize: 14; wrapMode: Text.WordWrap; width: parent.width - 32; horizontalAlignment: Text.AlignHCenter }
        Timer { id: toastTimer; interval: 3000; onTriggered: toastHide.start() }
        NumberAnimation { id: toastShow; target: toast; property: "opacity"; to: 1.0; duration: 200 }
        NumberAnimation { id: toastHide; target: toast; property: "opacity"; to: 0.0; duration: 300 }
        function show(message) { toastText.text = message; toastShow.start(); toastTimer.restart() }
    }

    Connections
    {
        target: projectController
        function onCascadeUpdateRequested(successors, baseReason) {
            if (mainWindow.cascadeUpdateDialog)
                mainWindow.cascadeUpdateDialog.openWith(successors, baseReason, function(list, finalReason) {
                    for (var i = 0; i < list.length; i++) {
                        var s = list[i]
                        projectController.localGraphController.updateLocalTaskDates(
                            s.taskId, new Date(s.newStart), new Date(s.newEnd))
                    }
                })
        }
    }
}
