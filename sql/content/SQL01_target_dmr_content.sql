WITH target_parent AS (
    SELECT DISTINCT
        cr.r_object_id,
        cr.parent_id
    FROM dmr_content_r cr
    JOIN dm_sysobject_sp s
      ON s.r_object_id = cr.parent_id
    JOIN dm_cabinet_sp c
      ON c.r_object_id = s.i_cabinet_id
    WHERE c.object_name IN ({{CABINET_LIST}})
      AND s.i_is_deleted = 0
      AND c.i_has_folder = 1
      AND c.i_is_deleted = 0
),
parent_agg AS (
    SELECT
        r_object_id,
        STRING_AGG(CONVERT(nvarchar(max), parent_id), N'|')
            WITHIN GROUP (ORDER BY parent_id) AS parent_id
    FROM target_parent
    GROUP BY r_object_id
)
SELECT
    pa.parent_id,
    r.rendition,
    r.full_format,
    r.r_object_id,
    r.other_ticket,
    r.i_partition,
    r.i_is_replica,
    r.content_size,
    r.resolution,
    r.x_range,
    r.y_range,
    r.z_range,
    r.encoding,
    r.loss,
    r.transform_path,
    r.is_offline,
    r.is_archived,
    r.index_format,
    r.index_parent,
    r.full_content_size,
    r.other_file_size,
    r.content_state,
    r.r_content_hash
FROM dmr_content_sp r
JOIN parent_agg pa
  ON pa.r_object_id = r.r_object_id
WHERE r.rendition IN (0, 1, 2,3)
ORDER BY
    r.r_object_id,
    r.rendition,
    r.full_format