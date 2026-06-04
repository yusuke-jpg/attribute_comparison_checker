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

LEFT JOIN (
    SELECT
        rp.r_object_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.authors)), ''), '|')
            WITHIN GROUP (ORDER BY rp.authors) AS authors,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.keywords)), ''), '|')
            WITHIN GROUP (ORDER BY rp.keywords) AS keywords,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_composite_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_composite_id) AS r_composite_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_composite_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_composite_label) AS r_composite_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_component_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_component_label) AS r_component_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_order_no)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_order_no) AS r_order_no,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_version_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_version_label) AS r_version_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_aspect_name)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_aspect_name) AS r_aspect_name,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_folder_path)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_folder_path) AS r_folder_path,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_effective_date)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_effective_date) AS a_effective_date,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_expiration_date)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_expiration_date) AS a_expiration_date,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_publish_formats)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_publish_formats) AS a_publish_formats,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_effective_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_effective_label) AS a_effective_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_effective_flag)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_effective_flag) AS a_effective_flag,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_extended_properties)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_extended_properties) AS a_extended_properties,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.i_folder_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_folder_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.i_retainer_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.i_retainer_id) AS i_retainer_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.i_ancestor_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.i_ancestor_id) AS i_ancestor_id

    FROM dm_folder_rp rp
    GROUP BY rp.r_object_id
) rp_agg
  ON rp_agg.r_object_id = d.r_object_id

WHERE c.object_name IN ({{CABINET_LIST}})
  AND d.r_object_type LIKE N'ft\_%\_folder' ESCAPE '\'
  AND d.i_is_deleted = 0
  AND c.i_has_folder = 1
  AND c.i_is_deleted = 0

ORDER BY d.object_name DESC