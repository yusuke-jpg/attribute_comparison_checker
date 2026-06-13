SELECT
    d.r_object_id,
    rp_agg.object_name,
    d.object_name,
    rp_agg.r_version_label,
    d.owner_name,
    d.r_modifier,
    d.acl_domain,
    d.acl_name,

    N'-' AS lifecycle_status,
    N'-' AS document_number,
    N'-' AS field,
    N'-' AS theme_name,
    N'-' AS doc_language,
    N'-' AS study_type,
    N'-' AS study_code,
    N'-' AS template_flag,
    N'-' AS copy_status,
    N'-' AS signature_flag,
    N'-' AS wf_coordinator,
    N'-' AS text_value,
    N'-' AS remarks,
    N'-' AS appr_date,
    N'-' AS document_type,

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

-- 繰り返し属性を 1ドキュメント1行に集約（SQL Server 8711回避のため列ごとに相関集計）
OUTER APPLY (
    SELECT
        r_composite_id = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.r_composite_id), N',')
                   WITHIN GROUP (ORDER BY rp2.r_composite_id)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        r_composite_label = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.r_composite_label), N',')
                   WITHIN GROUP (ORDER BY rp2.r_composite_label)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        r_component_label = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.r_component_label), N',')
                   WITHIN GROUP (ORDER BY rp2.r_component_label)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        r_order_no = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.r_order_no), N',')
                   WITHIN GROUP (ORDER BY rp2.r_order_no)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        r_version_label = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.r_version_label), N',')
                   WITHIN GROUP (ORDER BY rp2.r_version_label)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        r_aspect_name = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.r_aspect_name), N',')
                   WITHIN GROUP (ORDER BY rp2.r_aspect_name)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),

        a_effective_date = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.a_effective_date), N',')
                   WITHIN GROUP (ORDER BY rp2.a_effective_date)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        a_expiration_date = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.a_expiration_date), N',')
                   WITHIN GROUP (ORDER BY rp2.a_expiration_date)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        a_publish_formats = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.a_publish_formats), N',')
                   WITHIN GROUP (ORDER BY rp2.a_publish_formats)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        a_effective_label = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.a_effective_label), N',')
                   WITHIN GROUP (ORDER BY rp2.a_effective_label)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        a_effective_flag = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.a_effective_flag), N',')
                   WITHIN GROUP (ORDER BY rp2.a_effective_flag)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        a_extended_properties = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.a_extended_properties), N',')
                   WITHIN GROUP (ORDER BY rp2.a_extended_properties)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),

        i_retainer_id = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.i_retainer_id), N',')
                   WITHIN GROUP (ORDER BY rp2.i_retainer_id)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        authors = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.authors), N',')
                   WITHIN GROUP (ORDER BY rp2.authors)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        keywords = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.keywords), N',')
                   WITHIN GROUP (ORDER BY rp2.keywords)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),

        i_folder_id = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), rp2.i_folder_id), N',')
                   WITHIN GROUP (ORDER BY rp2.i_folder_id)
            FROM dm_document_rp rp2
            WHERE rp2.r_object_id = d.r_object_id
        ),
        object_name = (
            SELECT STRING_AGG(CONVERT(nvarchar(max), f2.object_name), N',')
                   WITHIN GROUP (ORDER BY rp2.i_folder_id)
            FROM dm_document_rp rp2
            LEFT JOIN dm_folder_sp f2
              ON f2.r_object_id = rp2.i_folder_id
            WHERE rp2.r_object_id = d.r_object_id
        )
) rp_agg

WHERE c.object_name IN ({{CABINET_LIST}})
  AND d.r_object_type = N'dm_document'
  AND d.i_is_deleted = 0
  AND c.i_has_folder = 1
  AND c.i_is_deleted = 0
ORDER BY d.object_name DESC;
