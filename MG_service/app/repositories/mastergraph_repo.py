# app/repositories/mastergraph_repo.py
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from typing import Optional, List, Tuple
from uuid import UUID
from app.models.mastergraph import Mastergraph
from app.models.mg_task import MgTask
from app.models.mg_dependency import MgDependency
from app.models.mg_group import MgGroup
from app.models.task_group import TaskGroup
from app.config import load_bus_instances


class MastergraphRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ---------- Mastergraph ----------

    async def list_by_project_ids(self, project_ids: List[int]) -> List[Mastergraph]:
        if not project_ids:
            return []
        result = await self.db.execute(
            select(Mastergraph).where(
                Mastergraph.project_id.in_(project_ids),
                Mastergraph.is_deleted == False,
            )
        )
        return result.scalars().all()

    async def get_by_id(self, mg_id: UUID) -> Optional[Mastergraph]:
        result = await self.db.execute(
            select(Mastergraph).where(
                Mastergraph.mg_id == mg_id,
                Mastergraph.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_project_id(self, project_id: int) -> Optional[Mastergraph]:
        result = await self.db.execute(
            select(Mastergraph).where(
                Mastergraph.project_id == project_id,
                Mastergraph.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    async def create(self, project_id: int, name: str, created_by: Optional[int]) -> Mastergraph:
        mg = Mastergraph(project_id=project_id, name=name, created_by=created_by, version=1)
        self.db.add(mg)
        await self.db.commit()
        await self.db.refresh(mg)
        return mg

    # ---------- Tasks ----------

    async def get_tasks(self, mg_id: UUID) -> List[MgTask]:
        result = await self.db.execute(
            select(MgTask).where(
                MgTask.mg_id == mg_id,
                MgTask.is_deleted == False,
            ).order_by(MgTask.group_id, MgTask.sort_order)
        )
        return result.scalars().all()

    async def get_task_by_id(self, mg_id: UUID, task_id: UUID) -> Optional[MgTask]:
        result = await self.db.execute(
            select(MgTask).where(
                MgTask.task_id == task_id,
                MgTask.mg_id == mg_id,
                MgTask.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    async def get_task_max_sort_order(self, mg_id: UUID, group_id: str) -> int:
        """max(sort_order) + 1 в пределах (mg_id, group_id)."""
        result = await self.db.execute(
            select(func.coalesce(func.max(MgTask.sort_order), -1)).where(
                MgTask.mg_id == mg_id,
                MgTask.group_id == group_id,
                MgTask.is_deleted == False,
            )
        )
        return (result.scalar() or -1) + 1

    async def get_task_sort_order(self, mg_id: UUID, task_id: UUID) -> Optional[int]:
        result = await self.db.execute(
            select(MgTask.sort_order).where(
                MgTask.task_id == task_id,
                MgTask.mg_id == mg_id,
                MgTask.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    async def shift_task_sort_orders(self, mg_id: UUID, group_id: str,
                                      from_order: int, delta: int,
                                      exclude_task_id: Optional[UUID] = None,
                                      to_order: Optional[int] = None) -> None:
        q = select(MgTask.task_id, MgTask.sort_order).where(
            MgTask.mg_id == mg_id,
            MgTask.group_id == group_id,
            MgTask.sort_order >= from_order,
            MgTask.is_deleted == False,
        )
        if to_order is not None:
            q = q.where(MgTask.sort_order <= to_order)
        if exclude_task_id:
            q = q.where(MgTask.task_id != exclude_task_id)
        rows = (await self.db.execute(q)).all()
        # delta=+1: сначала большие sort_order; delta=-1: сначала маленькие
        rows_sorted = sorted(rows, key=lambda r: r[1], reverse=(delta > 0))
        for row in rows_sorted:
            await self.db.execute(
                update(MgTask)
                .where(MgTask.task_id == row[0])
                .values(sort_order=row[1] + delta)
            )
        await self.db.flush()

    async def reorder_task(self, mg_id: UUID, task_id: UUID, new_sort_order: int) -> bool:
        """
        Перемещает задачу в new_sort_order (0-based) в пределах её группы.
        Возвращает True, если изменено, False, если уже на месте / не найдено.
        """
        task = await self.get_task_by_id(mg_id, task_id)
        if not task:
            return False
        old_order = task.sort_order
        if old_order == new_sort_order:
            return True
        # 1) Уводим task в безопасное место (вне 0..N-1), чтобы не конфликтовать
        #    с соседом, который временно займёт old_order при сдвиге.
        task.sort_order = -1000000
        await self.db.flush()
        # 2) Сдвигаем соседей
        if new_sort_order < old_order:
            # Движение вверх: освобождаем new, сдвигая [new, old-1] на +1.
            await self.shift_task_sort_orders(mg_id, task.group_id, new_sort_order, +1,
                                              exclude_task_id=task_id)
        else:
            # Движение вниз: сдвигаем (old, new] на -1, не включая new+1.
            await self.shift_task_sort_orders(mg_id, task.group_id, old_order + 1, -1,
                                              exclude_task_id=task_id, to_order=new_sort_order)
        # 3) Ставим task на new
        task.sort_order = new_sort_order
        task.version += 1
        await self.db.flush()
        return True

    # ---------- Dependencies ----------

    async def get_dependencies(self, mg_id: UUID) -> List[MgDependency]:
        result = await self.db.execute(
            select(MgDependency).where(
                MgDependency.mg_id == mg_id,
                MgDependency.is_deleted == False,
            )
        )
        return result.scalars().all()

    async def get_dependency(self, mg_id: UUID, dep_id: UUID) -> Optional[MgDependency]:
        result = await self.db.execute(
            select(MgDependency).where(
                MgDependency.dep_id == dep_id,
                MgDependency.mg_id == mg_id,
                MgDependency.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    # ---------- Groups ----------

    async def get_groups_for_mg(self, mg_id: UUID) -> List[dict]:
        bus_instances = load_bus_instances()
        result = await self.db.execute(
            select(MgGroup, TaskGroup)
            .join(TaskGroup, TaskGroup.group_id == MgGroup.group_id)
            .where(
                MgGroup.mg_id == mg_id,
                MgGroup.is_deleted == False,
                TaskGroup.is_deleted == False,
            )
            .order_by(MgGroup.sort_order, MgGroup.group_id)
        )
        rows = result.all()
        return [
            {
                "group_id": g.group_id,
                "name": tg.name,
                "description": tg.description,
                "bus_instance_id": tg.bus_instance_id,
                "bus_url": bus_instances.get(g.group_id, bus_instances.get("other_bus", {})).get("url"),
                "sort_order": g.sort_order,
            }
            for g, tg in rows
        ]

    async def get_group(self, mg_id: UUID, group_id: str) -> Optional[MgGroup]:
        result = await self.db.execute(
            select(MgGroup).where(
                MgGroup.mg_id == mg_id,
                MgGroup.group_id == group_id,
                MgGroup.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    async def get_group_max_sort_order(self, mg_id: UUID) -> int:
        result = await self.db.execute(
            select(func.coalesce(func.max(MgGroup.sort_order), -1)).where(
                MgGroup.mg_id == mg_id,
                MgGroup.is_deleted == False,
            )
        )
        return (result.scalar() or -1) + 1

    async def get_group_sort_order(self, mg_id: UUID, group_id: str) -> Optional[int]:
        result = await self.db.execute(
            select(MgGroup.sort_order).where(
                MgGroup.mg_id == mg_id,
                MgGroup.group_id == group_id,
                MgGroup.is_deleted == False,
            )
        )
        return result.scalar_one_or_none()

    async def shift_group_sort_orders(self, mg_id: UUID, from_order: int, delta: int,
                                       exclude_group_id: Optional[str] = None,
                                       to_order: Optional[int] = None) -> None:
        q = select(MgGroup.mg_group_id, MgGroup.sort_order).where(
            MgGroup.mg_id == mg_id,
            MgGroup.sort_order >= from_order,
            MgGroup.is_deleted == False,
        )
        if to_order is not None:
            q = q.where(MgGroup.sort_order <= to_order)
        if exclude_group_id:
            q = q.where(MgGroup.group_id != exclude_group_id)
        rows = (await self.db.execute(q)).all()
        rows_sorted = sorted(rows, key=lambda r: r[1], reverse=(delta > 0))
        for row in rows_sorted:
            await self.db.execute(
                update(MgGroup)
                .where(MgGroup.mg_group_id == row[0])
                .values(sort_order=row[1] + delta)
            )
        await self.db.flush()

    async def reorder_group(self, mg_id: UUID, group_id: str, new_sort_order: int) -> bool:
        group = await self.get_group(mg_id, group_id)
        if not group:
            return False
        old_order = group.sort_order
        if old_order == new_sort_order:
            return True
        # 1) Уводим group в безопасное место
        group.sort_order = -1000000
        await self.db.flush()
        # 2) Сдвигаем соседей
        if new_sort_order < old_order:
            await self.shift_group_sort_orders(mg_id, new_sort_order, +1, exclude_group_id=group_id)
        else:
            await self.shift_group_sort_orders(mg_id, old_order + 1, -1,
                                               exclude_group_id=group_id, to_order=new_sort_order)
        # 3) Ставим group на new
        group.sort_order = new_sort_order
        await self.db.flush()
        return True

    async def next_sort_order(self, mg_id: UUID) -> int:
        """Устаревшее. Оставлено для совместимости. Используйте get_group_max_sort_order."""
        return await self.get_group_max_sort_order(mg_id)

    async def min_sort_order(self, mg_id: UUID) -> int:
        """Устаревшее. Оставлено для совместимости."""
        result = await self.db.execute(
            select(func.coalesce(func.min(MgGroup.sort_order), 0)).where(
                MgGroup.mg_id == mg_id,
                MgGroup.is_deleted == False,
            )
        )
        return (result.scalar() or 0) - 1

    async def is_pure(self, mg_id: UUID) -> bool:
        groups_count = await self.db.execute(
            select(func.count(MgGroup.mg_group_id)).where(
                MgGroup.mg_id == mg_id,
                MgGroup.is_deleted == False,
            )
        )
        tasks_count = await self.db.execute(
            select(func.count(MgTask.task_id)).where(
                MgTask.mg_id == mg_id,
                MgTask.is_deleted == False,
            )
        )
        return (groups_count.scalar() or 0) == 0 and (tasks_count.scalar() or 0) == 0

    async def task_exists(self, mg_id: UUID, group_id: str, title: str) -> bool:
        result = await self.db.execute(
            select(func.count(MgTask.task_id)).where(
                MgTask.mg_id == mg_id,
                MgTask.group_id == group_id,
                MgTask.title == title,
                MgTask.is_deleted == False,
            )
        )
        return (result.scalar() or 0) > 0

    async def get_conflicts(self, mg_id: UUID, pairs: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
        if not pairs:
            return []
        titles = [t for _, t in pairs]
        result = await self.db.execute(
            select(MgTask.group_id, MgTask.title).where(
                MgTask.mg_id == mg_id,
                MgTask.is_deleted == False,
                MgTask.title.in_(titles),
            )
        )
        existing = set((g, t) for g, t in result.all())
        return [(g, t) for (g, t) in pairs if (g, t) in existing]

    async def get_date_history(self, mg_id: UUID) -> dict:
        from app.models.mg_event import MgEvent
        result = await self.db.execute(
            select(MgEvent)
            .where(
                MgEvent.mg_id == mg_id,
                MgEvent.entity_type == "task",
                MgEvent.field == "dates",
            )
            .order_by(MgEvent.created_at.asc())
        )
        events = result.scalars().all()
        history = {}
        for e in events:
            tid = str(e.entity_id)
            old = e.old_value or {}
            new = e.new_value or {}
            history.setdefault(tid, []).append({
                "old_start": old.get("start_date"),
                "old_end": old.get("end_date"),
                "new_start": new.get("start_date"),
                "new_end": new.get("end_date"),
                "reason": e.reason,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "actor_id": e.actor_id,
            })
        return history

    async def get_milestone_history(self, mg_id: UUID) -> dict:
        """История переносов вех: {milestone_id: [{old_planned, new_planned, reason, created_at, actor_id}]}."""
        from app.models.mg_event import MgEvent
        result = await self.db.execute(
            select(MgEvent)
            .where(
                MgEvent.mg_id == mg_id,
                MgEvent.entity_type == "milestone",
                MgEvent.event_type == "reschedule",
            )
            .order_by(MgEvent.created_at.asc())
        )
        events = result.scalars().all()
        history = {}
        for e in events:
            mid = str(e.entity_id)
            old = e.old_value or {}
            new = e.new_value or {}
            history.setdefault(mid, []).append({
                "old_planned": old.get("planned_date"),
                "new_planned": new.get("planned_date"),
                "reason": e.reason,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "actor_id": e.actor_id,
            })
        return history
