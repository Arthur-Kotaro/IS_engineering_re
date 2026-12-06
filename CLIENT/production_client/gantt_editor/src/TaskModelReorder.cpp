// TaskModelReorder.cpp
// Reorder задач: optimistic (клиент) + applyReorderFromServer (WS diff).
// Вынесено из TaskModel.cpp (файл > 350 строк → делим по назначению).
//
// ВАЖНО: reorder — ТОЛЬКО в пределах группы (бэкенд не поддерживает перенос
// задач между группами; drag по ТЗ блокируется за пределами группы).

#include "TaskModel.h"

#include <QDebug>

namespace {
// Индексы в m_tasks для задач группы (в порядке следования).
QList<int> groupIndices(const QList<TaskModel::Task>& tasks, const QString& groupId)
{
    QList<int> out;
    for (int i = 0; i < tasks.size(); ++i)
        if (tasks[i].groupId == groupId)
            out.append(i);
    return out;
}
} // namespace

void TaskModel::reorderTask(const QString& taskId, int newSortOrder)
{
    int index = findTaskIndex(taskId);
    if (index < 0)
        return;

    const QString groupId = m_tasks[index].groupId;
    const QList<int> groupIdx = groupIndices(m_tasks, groupId);
    if (newSortOrder < 0 || newSortOrder >= groupIdx.size())
        return;

    const int oldGroupPos = groupIdx.indexOf(index);
    if (oldGroupPos < 0 || oldGroupPos == newSortOrder)
        return;

    const int targetGlobal = groupIdx[newSortOrder];
    beginMoveRows(QModelIndex(),
                  index, index,
                  QModelIndex(),
                  targetGlobal > index ? targetGlobal + 1 : targetGlobal);
    m_tasks.move(index, targetGlobal);
    endMoveRows();
    emit taskDatesChanged(taskId);
    emit countChanged();
    qDebug() << "[TaskModel] reorderTask" << taskId << "group" << groupId
             << "->" << newSortOrder << "(old pos" << oldGroupPos << ")";
}

void TaskModel::applyReorderFromServer(const QString& taskId, int newSortOrder, const QString& groupId)
{
    Q_UNUSED(groupId)
    int index = findTaskIndex(taskId);
    if (index < 0)
        return;

    const QString gid = m_tasks[index].groupId;
    const QList<int> groupIdx = groupIndices(m_tasks, gid);
    if (newSortOrder < 0 || newSortOrder >= groupIdx.size())
        return;

    const int oldGroupPos = groupIdx.indexOf(index);
    if (oldGroupPos == newSortOrder)
        return;

    const int targetGlobal = groupIdx[newSortOrder];
    beginMoveRows(QModelIndex(),
                  index, index,
                  QModelIndex(),
                  targetGlobal > index ? targetGlobal + 1 : targetGlobal);
    m_tasks.move(index, targetGlobal);
    endMoveRows();
    emit taskDatesChanged(taskId);
    emit countChanged();
    qDebug() << "[TaskModel] applyReorderFromServer" << taskId
             << "->" << newSortOrder;
}
