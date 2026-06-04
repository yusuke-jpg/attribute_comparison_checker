SELECT
    dc.parent_id,
    dd1.object_name AS parent_name,
    dc.component_id,
    dd2.object_name AS component_name,
    dc.r_object_id,
    dc.version_label,
    dc.order_no,
    dc.use_node_ver_label,
    dc.follow_assembly,
    dc.copy_child
FROM dmr_containment_sp AS dc
JOIN dm_document_sp AS dd1
  ON dc.parent_id = dd1.r_object_id
JOIN dm_document_sp AS dd2
  ON dc.component_id = dd2.r_object_id
JOIN dm_cabinet_sp AS c
  ON dd1.i_cabinet_id = c.r_object_id
WHERE c.object_name IN ({{CABINET_LIST}})
  AND dd1.i_is_deleted = 0
  AND dd2.i_is_deleted = 0
  AND c.i_is_deleted = 0
ORDER BY dd1.object_name DESC, dd2.object_name DESC;
