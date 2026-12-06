pragma Singleton
import QtQuick 6.0

QtObject
{
    id: root

    // ---- Hover (общий для LeftPanel и GridArea) ----
    property string hoveredTaskId: ""

    // ---- Drag state ----
    property bool isDragging: false
    property bool isGroupDrag: false
    property string draggedTaskId: ""
    property string draggedGroupId: ""
    property string targetGroupId: ""

    property int currentTargetIndex: -1

    property real ghostTaskY: -1
    property real ghostGroupY: -1

    property real groupDragDelta: 0
    property real groupDragBaseY: 0
    property int draggedGroupRowCount: 1
    property int draggedGroupHeaderIndex: -1
    property int draggedGroupIndex: -1
    property real draggedGroupMidY: 0

    property real groupTopY: 0
    property real groupBottomY: 0
    property int taskGroupHeaderIndex: -1
    property int draggedTaskIndex: -1
    property int rowHeight: 40

    signal dragStarted(string taskId, string groupId)
    signal dragMoved(string taskId, int targetIndex, real ghostY)
    signal dragFinished(string taskId, int targetIndex, string groupId)
    signal dragCancelled()
    signal centerTaskRequested(string taskId)

    function requestCenterTask(taskId)
    {
        centerTaskRequested(taskId)
    }

    function reset()
    {
        isDragging = false
        isGroupDrag = false
        draggedTaskId = ""
        draggedGroupId = ""
        targetGroupId = ""
        currentTargetIndex = -1
        ghostTaskY = -1
        ghostGroupY = -1
        groupDragDelta = 0
        groupDragBaseY = 0
        draggedGroupRowCount = 1
        draggedGroupHeaderIndex = -1
        draggedGroupIndex = -1
        draggedGroupMidY = 0
        taskGroupHeaderIndex = -1
        draggedTaskIndex = -1
    }

    function startTaskDrag(taskId, groupId, taskIndex, groupHeaderIndex, topY, bottomY)
    {
        reset()
        draggedTaskId = taskId
        draggedGroupId = groupId
        targetGroupId = groupId
        isGroupDrag = false
        isDragging = true
        draggedTaskIndex = taskIndex
        taskGroupHeaderIndex = groupHeaderIndex
        groupTopY = topY
        groupBottomY = bottomY
        dragStarted(taskId, groupId)
    }

    function startGroupDrag(groupId, groupIndex, baseY, rowCount, headerIndex)
    {
        reset()
        draggedGroupId = groupId
        draggedGroupIndex = groupIndex
        isGroupDrag = true
        isDragging = true
        groupDragBaseY = baseY
        groupDragDelta = 0
        draggedGroupRowCount = Math.max(1, rowCount)
        draggedGroupHeaderIndex = headerIndex
        draggedGroupMidY = baseY + (rowCount * rowHeight) / 2
        ghostGroupY = baseY
        dragStarted("", groupId)
    }

    function moveTaskDrag(y, targetIndex)
    {
        if (!isDragging || isGroupDrag) return
        var clampedY = Math.max(groupTopY, Math.min(groupBottomY - rowHeight, y))
        ghostTaskY = clampedY
        currentTargetIndex = targetIndex
        dragMoved(draggedTaskId, targetIndex, clampedY)
    }

    function moveGroupDrag(y)
    {
        if (!isDragging || !isGroupDrag) return
        var desired = Math.max(0, y)
        groupDragDelta = desired - groupDragBaseY
        ghostGroupY = desired
        draggedGroupMidY = desired + (draggedGroupRowCount * rowHeight) / 2
        dragMoved("", currentTargetIndex, desired)
    }

    function setGroupTargetIndex(idx)
    {
        if (!isDragging || !isGroupDrag) return
        currentTargetIndex = idx
    }

    function finishDrag()
    {
        if (!isDragging) return
        var tid = draggedTaskId
        var gid = draggedGroupId
        var ti = currentTargetIndex
        var tg = targetGroupId
        reset()
        dragFinished(tid, ti, gid)
        targetGroupId = tg
    }

    function cancelDrag()
    {
        if (!isDragging) return
        reset()
        dragCancelled()
    }
}
