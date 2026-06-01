SELECT
    CASE
        WHEN ds.r_object_type = N'd2c_snapshot' THEN N'D2Snapshot'
        WHEN dd.r_object_type = N'dm_document' THEN N'legacySnapshot'
    END AS snapshot_type,
    da.book_id,
    da.parent_id,
    da.component_id,
    da.component_chron_id,
    da.order_no,
    da.depth_no,
    da.path_name,
    da.r_object_id,
    da.a_contain_type,
    da.a_contain_desc,
    da.i_partition,
    da.i_is_replica,
    da.i_vstamp
FROM dm_assembly_sp da
LEFT JOIN d2c_snapshot_sp ds
  ON ds.r_object_id = da.book_id
LEFT JOIN dm_document_sp dd
  ON dd.r_object_id = da.book_id
WHERE (
        ds.r_object_id IS NOT NULL
    AND ds.r_object_type = N'd2c_snapshot'
    AND ds.i_is_deleted = 0
    AND EXISTS (
        SELECT 1
        FROM dm_cabinet_sp c
        WHERE c.r_object_id = ds.i_cabinet_id
          AND c.object_name IN ({{CABINET_LIST}})
          AND c.i_has_folder = 1
          AND c.i_is_deleted = 0
    )
)
OR (
        dd.r_object_id IS NOT NULL
    AND dd.r_object_type = N'dm_document'
    AND dd.i_is_deleted = 0
    AND EXISTS (
        SELECT 1
        FROM dm_cabinet_sp c
        WHERE c.r_object_id = dd.i_cabinet_id
          AND c.object_name IN ({{CABINET_LIST}})
          AND c.i_has_folder = 1
          AND c.i_is_deleted = 0
    )
)
ORDER BY
    da.book_id,
    da.depth_no,
    da.order_no,
    da.r_object_id
