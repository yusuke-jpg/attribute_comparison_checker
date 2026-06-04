SELECT
    /* ===== 基本属性 ===== */
    d.r_object_id,
    d.r_object_type,
    rp_agg.folder_name,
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

    /* ===== a_ 系属性 ===== */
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

    /* ===== i_ 系属性 ===== */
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

    /* ===== r_ 系属性 ===== */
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
    d.r_resume_state,

    /* ===== カスタム属性 ===== */
    rp_agg.att_link_reviewer2,
    rp_agg.att_link_reviewer1,
    d.att_section_in_ectd,
    d.att_template_region,
    d.att_document_type,
    rp_agg.att_link_coordinator,
    d.att_disclosure_range,
    TO_CHAR(d.att_scheduled_date, 'YYYY-MM-DD HH24:MI:SS') AS att_scheduled_date,
    TO_CHAR(d.att_legacy_creation_date, 'YYYY-MM-DD HH24:MI:SS') AS att_legacy_creation_date,
    d.att_e_sign_flag,
    rp_agg.att_link_author,
    d.att_template_list,
    d.att_legacy_object_id,
    rp_agg.att_link_qc,
    rp_agg.att_link_qa,
    d.att_product_id,
    d.att_status_name,
    rp_agg.att_link_approver,
    d.att_language_name,
    rp_agg.att_link_specqc,
    TO_CHAR(d.att_legacy_modify_date, 'YYYY-MM-DD HH24:MI:SS') AS att_legacy_modify_date,
    rp_agg.att_safe_admin,
    rp_agg.att_safe_author_jp,
    rp_agg.att_safe_viewer_jp,
    rp_agg.att_safe_reviewer2,
    rp_agg.att_safe_reviewer1,
    rp_agg.att_safe_qa_jp,
    rp_agg.att_safe_qc_jp,
    rp_agg.att_safe_specqc_jp,
    rp_agg.att_safe_approver,
    rp_agg.att_safe_qc,
    rp_agg.att_safe_qa,
    rp_agg.att_safe_author,
    rp_agg.att_safe_coordinator_jp,
    rp_agg.att_safe_admin_jp,
    rp_agg.att_safe_reviewer1_jp,
    rp_agg.att_safe_reviewer2_jp,
    rp_agg.att_safe_approver_jp,
    rp_agg.att_safe_specqc,
    rp_agg.att_safe_viewer,
    rp_agg.att_safe_coordinator

FROM dt_safe_ind_review_approval_sp d

JOIN dm_cabinet_sp c
  ON d.i_cabinet_id = c.r_object_id

/* 繰り返し属性を1文書1行に集約 */
LEFT JOIN (
    SELECT
        rp.r_object_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_version_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_version_label) AS r_version_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.authors)), ''), '|')
            WITHIN GROUP (ORDER BY rp.authors) AS authors,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.keywords)), ''), '|')
            WITHIN GROUP (ORDER BY rp.keywords) AS keywords,

        LISTAGG(NULLIF(TRIM(TO_CHAR(TO_CHAR(rp.a_effective_date, 'YYYY-MM-DD HH24:MI:SS'))), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_effective_date) AS a_effective_date,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_effective_flag)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_effective_flag) AS a_effective_flag,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_effective_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_effective_label) AS a_effective_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(TO_CHAR(rp.a_expiration_date, 'YYYY-MM-DD HH24:MI:SS'))), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_expiration_date) AS a_expiration_date,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_extended_properties)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_extended_properties) AS a_extended_properties,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.a_publish_formats)), ''), '|')
            WITHIN GROUP (ORDER BY rp.a_publish_formats) AS a_publish_formats,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.i_folder_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS i_folder_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(f.object_name)), ''), '|')
            WITHIN GROUP (ORDER BY rp.i_folder_id) AS folder_name,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.i_retainer_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.i_retainer_id) AS i_retainer_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_aspect_name)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_aspect_name) AS r_aspect_name,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_component_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_component_label) AS r_component_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_composite_id)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_composite_id) AS r_composite_id,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.r_composite_label)), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_composite_label) AS r_composite_label,

        LISTAGG(NULLIF(TRIM(TO_CHAR(TO_CHAR(rp.r_order_no))), ''), '|')
            WITHIN GROUP (ORDER BY rp.r_order_no) AS r_order_no,

        /* ===== カスタム繰り返し属性 ===== */
        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_reviewer2)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_reviewer2) AS att_link_reviewer2,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_reviewer1)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_reviewer1) AS att_link_reviewer1,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_coordinator)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_coordinator) AS att_link_coordinator,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_author)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_author) AS att_link_author,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_qc)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_qc) AS att_link_qc,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_qa)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_qa) AS att_link_qa,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_approver)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_approver) AS att_link_approver,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_specqc)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_link_specqc) AS att_link_specqc,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_admin)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_admin) AS att_safe_admin,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_author_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_author_jp) AS att_safe_author_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_viewer_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_viewer_jp) AS att_safe_viewer_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_reviewer2)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_reviewer2) AS att_safe_reviewer2,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_reviewer1)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_reviewer1) AS att_safe_reviewer1,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_qa_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_qa_jp) AS att_safe_qa_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_qc_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_qc_jp) AS att_safe_qc_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_specqc_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_specqc_jp) AS att_safe_specqc_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_approver)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_approver) AS att_safe_approver,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_qc)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_qc) AS att_safe_qc,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_qa)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_qa) AS att_safe_qa,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_author)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_author) AS att_safe_author,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_coordinator_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_coordinator_jp) AS att_safe_coordinator_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_admin_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_admin_jp) AS att_safe_admin_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_reviewer1_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_reviewer1_jp) AS att_safe_reviewer1_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_reviewer2_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_reviewer2_jp) AS att_safe_reviewer2_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_approver_jp)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_approver_jp) AS att_safe_approver_jp,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_specqc)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_specqc) AS att_safe_specqc,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_viewer)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_viewer) AS att_safe_viewer,

        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_safe_coordinator)), ''), '|')
            WITHIN GROUP (ORDER BY rp.att_safe_coordinator) AS att_safe_coordinator

    FROM dt_safe_ind_review_approval_rp rp

    LEFT JOIN dm_folder_sp f
      ON f.r_object_id = rp.i_folder_id

    GROUP BY
        rp.r_object_id
) rp_agg
  ON rp_agg.r_object_id = d.r_object_id

WHERE c.object_name IN ({{CABINET_LIST}})
  AND d.r_object_type = 'dt_safe_ind_review_approval'
  AND d.i_is_deleted = 0
  AND c.i_has_folder = 1
  AND c.i_is_deleted = 0

ORDER BY
    d.object_name DESC;
