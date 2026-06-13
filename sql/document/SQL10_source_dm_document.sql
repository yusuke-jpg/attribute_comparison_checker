SELECT
    d.r_object_id,
    rp_agg.object_name,
    d.object_name,
    rp_agg.r_version_label,
    d.owner_name,
    d.r_modifier,
    d.acl_domain,
    d.acl_name,

    '-' AS lifecycle_status,
    '-' AS document_number,
    '-' AS field,
    '-' AS theme_name,
    '-' AS doc_language,
    '-' AS study_type,
    '-' AS study_code,
    '-' AS template_flag,
    '-' AS copy_status,
    '-' AS signature_flag,
    '-' AS wf_coordinator,
    '-' AS text_value,
    '-' AS remarks,
    '-' AS appr_date,
    '-' AS document_type,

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

    d.i_partition,
    d.r_lock_owner,
    d.r_lock_machine,
    d.r_object_type,

    rp_agg.r_composite_id,
    rp_agg.r_composite_label,
    rp_agg.r_component_label,
    rp_agg.r_order_no,

    d.r_link_cnt,
    d.r_link_high_cnt,
    d.r_frzn_assembly_cnt,
    d.r_has_frzn_assembly,
    d.r_is_virtual_doc,
    d.r_page_cnt,
    d.r_content_size,

    d.r_immutable_flag,
    d.r_frozen_flag,
    d.r_has_events,
    d.r_creator_name,
    d.r_is_public,
    d.r_policy_id,
    d.r_resume_state,
    d.r_current_state,
    d.r_alias_set_id,
    d.r_full_content_size,

    rp_agg.r_aspect_name,

    d.a_application_type,
    d.a_status,
    d.a_is_hidden,
    d.a_retention_date,
    d.a_archive,
    d.a_compound_architecture,
    d.a_link_resolved,
    d.a_content_type,
    d.a_full_text,
    d.a_storage_type,
    d.a_special_app,

    rp_agg.a_effective_date,
    rp_agg.a_expiration_date,
    rp_agg.a_publish_formats,
    rp_agg.a_effective_label,
    rp_agg.a_effective_flag,

    d.a_category,
    d.a_is_template,
    d.a_controlling_app,
    rp_agg.a_extended_properties,
    d.a_is_signed,
    d.a_last_review_date,

    d.i_is_deleted,
    d.i_reference_cnt,
    d.i_has_folder,
    d.i_latest_flag,
    d.i_branch_cnt,
    d.i_direct_dsc,
    d.i_is_reference,
    d.i_retain_until,

    rp_agg.i_retainer_id,
    d.i_is_replica

FROM dm_document_sp d
JOIN dm_cabinet_sp c
  ON d.i_cabinet_id = c.r_object_id

/* 繰り返し属性を 1ドキュメント1行に集約（フォルダ名もここで作る） */
LEFT JOIN (
    SELECT
        rp.r_object_id,

        LISTAGG(rp.r_composite_id, ',')        WITHIN GROUP (ORDER BY rp.r_composite_id)        AS r_composite_id,
        LISTAGG(rp.r_composite_label, ',')     WITHIN GROUP (ORDER BY rp.r_composite_label)     AS r_composite_label,
        LISTAGG(rp.r_component_label, ',')     WITHIN GROUP (ORDER BY rp.r_component_label)     AS r_component_label,
        LISTAGG(rp.r_order_no, ',')            WITHIN GROUP (ORDER BY rp.r_order_no)            AS r_order_no,
        LISTAGG(rp.r_version_label, ',')       WITHIN GROUP (ORDER BY rp.r_version_label)       AS r_version_label,
        LISTAGG(rp.r_aspect_name, ',')         WITHIN GROUP (ORDER BY rp.r_aspect_name)         AS r_aspect_name,

        LISTAGG(rp.a_effective_date, ',')      WITHIN GROUP (ORDER BY rp.a_effective_date)      AS a_effective_date,
        LISTAGG(rp.a_expiration_date, ',')     WITHIN GROUP (ORDER BY rp.a_expiration_date)     AS a_expiration_date,
        LISTAGG(rp.a_publish_formats, ',')     WITHIN GROUP (ORDER BY rp.a_publish_formats)     AS a_publish_formats,
        LISTAGG(rp.a_effective_label, ',')     WITHIN GROUP (ORDER BY rp.a_effective_label)     AS a_effective_label,
        LISTAGG(rp.a_effective_flag, ',')      WITHIN GROUP (ORDER BY rp.a_effective_flag)      AS a_effective_flag,
        LISTAGG(rp.a_extended_properties, ',') WITHIN GROUP (ORDER BY rp.a_extended_properties) AS a_extended_properties,

        LISTAGG(rp.i_retainer_id, ',')         WITHIN GROUP (ORDER BY rp.i_retainer_id)         AS i_retainer_id,
        LISTAGG(rp.authors, ',')               WITHIN GROUP (ORDER BY rp.authors)               AS authors,
        LISTAGG(rp.keywords, ',')              WITHIN GROUP (ORDER BY rp.keywords)              AS keywords,

        LISTAGG(rp.i_folder_id, ',')           WITHIN GROUP (ORDER BY rp.i_folder_id)           AS i_folder_id,
        LISTAGG(f.object_name, ',')            WITHIN GROUP (ORDER BY rp.i_folder_id)           AS object_name
    FROM dm_document_rp rp
    LEFT JOIN dm_folder_sp f
      ON f.r_object_id = rp.i_folder_id
    GROUP BY rp.r_object_id
) rp_agg
  ON rp_agg.r_object_id = d.r_object_id

WHERE
      c.object_name IN ({{CABINET_LIST}})
  AND d.r_object_type = N'dm_document'
  AND d.i_is_deleted = 0
  AND c.i_has_folder = 1
  AND c.i_is_deleted = 0

ORDER BY d.object_name DESC
