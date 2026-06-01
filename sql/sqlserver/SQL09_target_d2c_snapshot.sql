SELECT
    d.r_object_id,
    d.r_object_type,
    d.object_name,
    rp_agg.r_version_label,
    d.owner_name,
    d.r_modifier,
    d.acl_domain,
    d.acl_name,
    d.r_is_virtual_doc,
    d.a_status,
    d.title,
    d.subject,
    rp_agg.authors,
    rp_agg.keywords,
    d.resolution_label,
    d.owner_permit,
    d.group_name,
    d.group_permit,
    d.world_permit,
    d.log_entry,
    d.language_code,
    d.a_application_type,
    d.a_archive,
    d.a_category,
    d.a_compound_architecture,
    d.a_content_type,
    d.a_controlling_app,
    rp_agg.a_effective_date,
    rp_agg.a_effective_flag,
    rp_agg.a_effective_label,
    rp_agg.a_expiration_date,
    rp_agg.a_extended_properties,
    d.a_full_text,
    d.a_is_hidden,
    d.a_is_signed,
    d.a_is_template,
    d.a_last_review_date,
    d.a_link_resolved,
    rp_agg.a_publish_formats,
    d.a_retention_date,
    d.a_special_app,
    d.a_storage_type,
    d.i_antecedent_id,
    d.i_branch_cnt,
    d.i_cabinet_id,
    d.i_chronicle_id,
    d.i_contents_id,
    rp_agg.i_folder_id,
    d.i_has_folder,
    d.i_is_deleted,
    d.i_is_reference,
    d.i_is_replica,
    d.i_latest_flag,
    d.i_partition,
    d.i_reference_cnt,
    d.i_retain_until,
    rp_agg.i_retainer_id,
    d.i_vstamp,
    d.r_access_date,
    d.r_alias_set_id,
    rp_agg.r_aspect_name,
    d.r_assembled_from_id,
    rp_agg.r_component_label,
    rp_agg.r_composite_id,
    rp_agg.r_composite_label,
    d.r_content_size,
    d.r_creation_date,
    d.r_creator_name,
    d.r_current_state,
    d.r_frozen_flag,
    d.r_frzn_assembly_cnt,
    d.r_full_content_size,
    d.r_has_events,
    d.r_has_frzn_assembly,
    d.r_immutable_flag,
    d.r_is_public,
    d.r_link_cnt,
    d.r_link_high_cnt,
    d.r_lock_date,
    d.r_lock_machine,
    d.r_lock_owner,
    d.r_modify_date,
    rp_agg.r_order_no,
    d.r_page_cnt,
    d.r_policy_id,
    d.r_resume_state
FROM d2c_snapshot_sp d
JOIN dm_cabinet_sp c
  ON d.i_cabinet_id = c.r_object_id
LEFT JOIN (
    SELECT
        rp.r_object_id,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_version_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_version_label,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.authors))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS authors,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.keywords))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS keywords,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(19), rp.a_effective_date, 120))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_effective_date,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_effective_flag))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_effective_flag,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_effective_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_effective_label,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(19), rp.a_expiration_date, 120))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_expiration_date,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_extended_properties))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_extended_properties,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_publish_formats))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_publish_formats,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.i_folder_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_folder_id,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.i_retainer_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_retainer_id,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_aspect_name))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_aspect_name,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_component_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_component_label,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_composite_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_composite_id,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_composite_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_composite_label,
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_order_no))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_order_no
    FROM d2c_snapshot_rp rp
    GROUP BY rp.r_object_id
) rp_agg
  ON rp_agg.r_object_id = d.r_object_id
WHERE c.object_name IN ({{CABINET_LIST}})
  AND d.r_object_type = N'd2c_snapshot'
  AND d.i_is_deleted = 0
  AND c.i_has_folder = 1
  AND c.i_is_deleted = 0
  AND EXISTS (
      SELECT 1
      FROM dm_assembly_sp da
      WHERE da.book_id = d.r_object_id
  )
ORDER BY d.object_name DESC
