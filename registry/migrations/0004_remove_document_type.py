from django.db import migrations


def remove_document_type(apps, schema_editor):
	with schema_editor.connection.cursor() as cursor:
		cursor.execute("SELECT to_regclass('public.document_type')")
		if cursor.fetchone()[0] is not None:
			cursor.execute(UPGRADE_SQL)


class Migration(migrations.Migration):
	dependencies = [("registry", "0003_reporting_role")]
	operations = [migrations.RunPython(remove_document_type)]


UPGRADE_SQL = """
DROP FUNCTION public.report_student_articles(bigint,text[],bigint);
DROP FUNCTION public.report_project_publications();
DROP FUNCTION public.get_rcni_articles_report(bigint,bigint);
DROP VIEW public.publication_report_data;
ALTER TABLE public.publication DROP COLUMN document_type_id RESTRICT;
DROP TABLE public.document_type RESTRICT;
CREATE INDEX publication_year_order_idx ON public.publication (publication_year DESC, publication_id);
CREATE VIEW public.publication_report_data AS
SELECT p.publication_id,p.title,p.project_id,p.doi,p.vak,
       v.title AS journal_name,b.citation AS bibliography,
       coalesce(p.publication_year::integer,extract(year FROM b.published_on)::integer) AS publication_year,
       m.value AS rcni_level,e.wos,e.scopus,e.speciality,s.status_name AS current_status
FROM public.publication p
LEFT JOIN public.venue v ON v.venue_id=p.venue_id
LEFT JOIN public.bibliographic_description b ON b.publication_id=p.publication_id
LEFT JOIN LATERAL (
    SELECT btrim(vm.value) AS value FROM public.venue_metrics vm
    WHERE vm.venue_id=p.venue_id AND upper(btrim(vm.rating_system)) IN ('РЦНИ','RCNI')
      AND upper(btrim(vm.kind)) IN ('УБС','UBS_LEVEL') AND vm.received_at<=CURRENT_TIMESTAMP
    ORDER BY vm.received_at DESC,vm.metric_id DESC LIMIT 1
) m ON true
LEFT JOIN LATERAL (
    SELECT max(pc.value) FILTER (WHERE lower(btrim(c.name))='wos') AS wos,
           max(pc.value) FILTER (WHERE lower(btrim(c.name))='scopus') AS scopus,
           max(pc.value) FILTER (WHERE lower(btrim(c.name))='специальность') AS speciality
    FROM public.publication_characteristics pc JOIN public.characteristic c ON c.characteristic_id=pc.characteristic_id
    WHERE pc.publication_id=p.publication_id
) e ON true
LEFT JOIN LATERAL (
    SELECT ps.status_name FROM public.publication_status ps WHERE ps.publication_id=p.publication_id
    ORDER BY ps.changed_at DESC,ps.event_order DESC LIMIT 1
) s ON true;

CREATE FUNCTION public.get_rcni_articles_report(p_internal_organization_id bigint,p_internal_department_id bigint DEFAULT NULL)
RETURNS TABLE (article_title text,journal_name text,doi text,internal_authors text,external_authors text,wos text,scopus text,bibliography text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM public.check_report_context(p_internal_organization_id,p_internal_department_id);
    RETURN QUERY SELECT r.title,r.journal_name,r.doi,n.internal_authors,n.external_authors,r.wos,r.scopus,r.bibliography
    FROM public.publication_report_data r
    LEFT JOIN public.report_author_groups(p_internal_organization_id,p_internal_department_id,NULL) n ON n.publication_id=r.publication_id
    WHERE r.rcni_level IN ('УБС1','УБС2')
      AND r.publication_year BETWEEN extract(year FROM CURRENT_DATE)::integer-4 AND extract(year FROM CURRENT_DATE)::integer
    ORDER BY r.publication_year DESC,r.publication_id;
END;
$$;

CREATE FUNCTION public.report_student_articles(p_internal_organization_id bigint,p_student_categories text[],p_internal_department_id bigint DEFAULT NULL)
RETURNS TABLE (article_title text,student_authors text,all_authors text,bibliography text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM public.check_report_context(p_internal_organization_id,p_internal_department_id,p_student_categories,true);
    RETURN QUERY SELECT r.title,n.student_authors,n.internal_authors,r.bibliography
    FROM public.publication_report_data r
    JOIN public.report_author_groups(p_internal_organization_id,p_internal_department_id,p_student_categories) n ON n.publication_id=r.publication_id
    WHERE n.has_internal_student ORDER BY r.publication_year DESC NULLS LAST,r.publication_id;
END;
$$;

CREATE FUNCTION public.report_project_publications()
RETURNS TABLE (project_name text,article_title text,rcni text,publication_year integer,current_status text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    RETURN QUERY SELECT pr.name,r.title,r.rcni_level,r.publication_year,r.current_status
    FROM public.publication_report_data r JOIN public.project pr ON pr.project_id=r.project_id
    ORDER BY CASE r.rcni_level WHEN 'УБС1' THEN 1 WHEN 'УБС2' THEN 2 WHEN 'УБС3' THEN 3 WHEN 'УБС4' THEN 4 ELSE 5 END,
        r.publication_year DESC NULLS LAST,pr.project_id,r.publication_id;
END;
$$;
"""
