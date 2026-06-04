SELECT
    d.r_object_id,
    d.object_name,
    d.title,
    d.subject,

    rp_agg.authors,
    rp_agg.keywords,

    d.resolution_label,
    d.owner_name,
    d.owner_permit,
    d.group_name,
    d.group_permit,
    d.world_permit,
    d.log_entry,
    d.acl_domain,
    d.acl_name,
    d.language_code,

    d.r_object_type,
    d.r_creation_date,
    d.r_modify_date,
    d.r_modifier,
    d.r_access_date,

    rp_agg.r_composite_id,
    rp_agg.r_composite_label,
    rp_agg.r_component_label,
    rp_agg.r_order_no,

    d.r_link_cnt,
    d.r_link_high_cnt,
    d.r_assembled_from_id,
    d.r_frzn_assembly_cnt,
    d.r_has_frzn_assembly,
    d.r_is_virtual_doc,
    d.r_page_cnt,
    d.r_content_size,
    d.r_lock_owner,
    d.r_lock_date,
    d.r_lock_machine,

    rp_agg.r_version_label,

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
    rp_agg.r_folder_path,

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
    rp_agg.i_folder_id,
    d.i_contents_id,
    d.i_cabinet_id,
    d.i_antecedent_id,
    d.i_chronicle_id,
    d.i_latest_flag,
    d.i_branch_cnt,
    d.i_direct_dsc,
    d.i_is_reference,
    d.i_retain_until,
    rp_agg.i_retainer_id,
    d.i_partition,
    d.i_is_replica,
    d.i_vstamp,
    rp_agg.i_ancestor_id

FROM dm_folder_sp d
JOIN dm_cabinet_sp c
  ON d.i_cabinet_id = c.r_object_id

OUTER APPLY (
    SELECT
        /* 8711回避：全て同一 ORDER BY に統一（ここでは rp.i_folder_id） */
        /* NULL / 空白は集約対象外。区切り文字はパイプ「|」。 */
        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.authors))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS authors,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.keywords))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS keywords,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_composite_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_composite_id,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_composite_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_composite_label,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_component_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_component_label,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_order_no))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_order_no,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_version_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_version_label,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_aspect_name))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_aspect_name,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.r_folder_path))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS r_folder_path,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(30), rp.a_effective_date, 120))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_effective_date,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(30), rp.a_expiration_date, 120))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_expiration_date,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_publish_formats))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_publish_formats,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_effective_label))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_effective_label,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_effective_flag))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_effective_flag,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.a_extended_properties))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS a_extended_properties,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.i_folder_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_folder_id,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.i_retainer_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_retainer_id,

        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.i_ancestor_id))), N''), N'|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_ancestor_id

    FROM dm_folder_rp rp
    WHERE rp.r_object_id = d.r_object_id
) rp_agg

WHERE c.object_name IN ({{CABINET_LIST}})
  AND d.r_object_type LIKE N'ft[_]%[_]folder'
  AND d.i_is_deleted = 0
  AND c.i_has_folder = 1
  AND c.i_is_deleted = 0

ORDER BY d.object_name DESC;
