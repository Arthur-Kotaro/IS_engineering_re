-- ============================================================
-- MG_service: Спираль 7.5 — уникальный sort_order для задач и групп
-- ============================================================
-- Цель: детерминированный порядок задач (в группе) и групп (в МГ).
-- До миграции sort_order у всех 0 → ORDER BY sort_order недетерминирован.
-- После: UNIQUE индексы + нормализация (ROW_NUMBER по created_at, task_id).

-- ============================================================
-- 1. mg_tasks: нормализация sort_order в пределах (mg_id, group_id)
-- ============================================================
WITH ranked AS (
    SELECT task_id,
           ROW_NUMBER() OVER (
               PARTITION BY mg_id, group_id
               ORDER BY sort_order, created_at, task_id
           ) - 1 AS new_sort_order
    FROM mg_tasks
    WHERE is_deleted = FALSE
)
UPDATE mg_tasks t
SET sort_order = r.new_sort_order
FROM ranked r
WHERE t.task_id = r.task_id;

-- ============================================================
-- 2. mg_groups: нормализация sort_order в пределах (mg_id)
-- ============================================================
WITH ranked AS (
    SELECT mg_group_id,
           ROW_NUMBER() OVER (
               PARTITION BY mg_id
               ORDER BY sort_order, created_at, group_id
           ) - 1 AS new_sort_order
    FROM mg_groups
    WHERE is_deleted = FALSE
)
UPDATE mg_groups g
SET sort_order = r.new_sort_order
FROM ranked r
WHERE g.mg_group_id = r.mg_group_id;

-- ============================================================
-- 3. UNIQUE индексы (частичные, только активные)
-- ============================================================
CREATE UNIQUE INDEX IF NOT EXISTS ux_mg_tasks_sort_active
    ON mg_tasks(mg_id, group_id, sort_order)
    WHERE is_deleted = FALSE;

CREATE UNIQUE INDEX IF NOT EXISTS ux_mg_groups_sort_active
    ON mg_groups(mg_id, sort_order)
    WHERE is_deleted = FALSE;
