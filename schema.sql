-- Авторы
CREATE TABLE public.author (
    author_id bigserial NOT NULL PRIMARY KEY,
    last_name text NOT NULL CHECK (btrim(last_name) <> ''),
    first_name text NOT NULL CHECK (btrim(first_name) <> ''),
    middle_name text CHECK (btrim(middle_name) <> '')
);

-- Дополнительные характеристики
CREATE TABLE public.characteristic (
    characteristic_id bigserial NOT NULL PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> ''),
    value_type text NOT NULL CHECK (btrim(value_type) <> ''),
    CHECK (value_type IN ('text','integer','numeric','boolean','date'))
);

-- Классификаторы
CREATE TABLE public.classifier (
    classifier_id bigserial NOT NULL PRIMARY KEY,
    code text NOT NULL CHECK (btrim(code) <> ''),
    name text NOT NULL CHECK (btrim(name) <> ''),
    version text NOT NULL CHECK (btrim(version) <> ''),
    UNIQUE (code, version)
);

-- Источники данных
CREATE TABLE public.data_source (
    source_id bigserial NOT NULL PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> ''),
    url text NOT NULL CHECK (btrim(url) <> '')
);

-- Ключевые слова
CREATE TABLE public.keyword (
    keyword_id bigserial NOT NULL PRIMARY KEY,
    original_text text NOT NULL CHECK (btrim(original_text) <> ''),
    search_form text NOT NULL CHECK (btrim(search_form) <> ''),
    language text CHECK (btrim(language) <> ''),
    UNIQUE (search_form, language)
);

-- Организации
CREATE TABLE public.organization (
    organization_id bigserial NOT NULL PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> '')
);

-- Проекты
CREATE TABLE public.project (
    project_id bigserial NOT NULL PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> ''),
    internal_id text CHECK (btrim(internal_id) <> '')
);

-- Рубрики
CREATE TABLE public.rubric (
    rubric_id bigserial NOT NULL PRIMARY KEY,
    code text NOT NULL CHECK (btrim(code) <> ''),
    name text NOT NULL CHECK (btrim(name) <> ''),
    path text NOT NULL CHECK (btrim(path) <> ''),
    CHECK (path ~ '^[^/]+(/[^/]+)*$')
);

-- Издания
CREATE TABLE public.venue (
    venue_id bigserial NOT NULL PRIMARY KEY,
    title text NOT NULL CHECK (btrim(title) <> ''),
    kind text NOT NULL CHECK (btrim(kind) <> '')
);

-- Сведения об обучении
CREATE TABLE public.author_education (
    education_id bigserial NOT NULL PRIMARY KEY,
    author_id bigint NOT NULL REFERENCES public.author (author_id) ON DELETE RESTRICT,
    category text NOT NULL CHECK (btrim(category) <> ''),
    valid_from date NOT NULL,
    valid_to date,
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);

-- Внешние идентификаторы авторов
CREATE TABLE public.author_identifiers (
    identifier_id bigserial NOT NULL PRIMARY KEY,
    author_id bigint NOT NULL REFERENCES public.author (author_id) ON DELETE RESTRICT,
    scheme text NOT NULL CHECK (btrim(scheme) <> ''),
    value text NOT NULL,
    UNIQUE (scheme, value),
    CHECK (scheme ~ '^[A-Z][A-Z0-9_]*$')
);

-- Варианты имени автора
CREATE TABLE public.author_name_variants (
    name_id bigserial NOT NULL PRIMARY KEY,
    author_id bigint NOT NULL REFERENCES public.author (author_id) ON DELETE RESTRICT,
    spelling text NOT NULL CHECK (btrim(spelling) <> ''),
    language text CHECK (btrim(language) <> '')
);

-- Состав классификаторов
CREATE TABLE public.classifier_rubrics (
    classifier_id bigint NOT NULL REFERENCES public.classifier (classifier_id) ON DELETE RESTRICT,
    rubric_id bigint NOT NULL REFERENCES public.rubric (rubric_id) ON DELETE RESTRICT,
    link_id bigserial NOT NULL PRIMARY KEY,
    UNIQUE (classifier_id, rubric_id)
);

-- Подразделения
CREATE TABLE public.department (
    department_id bigserial NOT NULL PRIMARY KEY,
    organization_id bigint NOT NULL REFERENCES public.organization (organization_id) ON DELETE RESTRICT,
    name text NOT NULL CHECK (btrim(name) <> ''),
    UNIQUE (organization_id, name)
);

-- Парсеры и исходные данные
CREATE TABLE public.parser (
    parser_id bigserial NOT NULL PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES public.data_source (source_id) ON DELETE RESTRICT,
    raw_data jsonb,
    value text,
    CHECK (raw_data IS NULL OR jsonb_typeof(raw_data) = 'object')
);

-- Публикации
CREATE TABLE public.publication (
    publication_id bigserial NOT NULL PRIMARY KEY,
    project_id bigint REFERENCES public.project (project_id) ON DELETE RESTRICT,
    venue_id bigint REFERENCES public.venue (venue_id) ON DELETE RESTRICT,
    title text NOT NULL CHECK (btrim(title) <> ''),
    publication_year smallint,
    doi text CHECK (btrim(doi) <> ''),
    url text CHECK (btrim(url) <> ''),
    source_file text CHECK (btrim(source_file) <> ''),
    udc text CHECK (btrim(udc) <> ''),
    vak text CHECK (btrim(vak) <> ''),
    abstract text,
    UNIQUE (doi),
    CHECK (publication_year BETWEEN 1 AND 9999),
    CHECK (doi = lower(btrim(doi)) AND doi ~ '^10\.[0-9]{4,}/[^[:space:]]+$')
);

-- Идентификаторы изданий
CREATE TABLE public.venue_identifiers (
    identifier_id bigserial NOT NULL PRIMARY KEY,
    venue_id bigint NOT NULL REFERENCES public.venue (venue_id) ON DELETE RESTRICT,
    scheme text NOT NULL CHECK (btrim(scheme) <> ''),
    value text NOT NULL,
    UNIQUE (scheme, value),
    CHECK (scheme ~ '^[A-Z][A-Z0-9_]*$')
);

-- Показатели изданий
CREATE TABLE public.venue_metrics (
    metric_id bigserial NOT NULL PRIMARY KEY,
    venue_id bigint NOT NULL REFERENCES public.venue (venue_id) ON DELETE RESTRICT,
    source_id bigint NOT NULL REFERENCES public.data_source (source_id) ON DELETE RESTRICT,
    kind text NOT NULL CHECK (btrim(kind) <> ''),
    value text NOT NULL,
    rating_system text NOT NULL CHECK (btrim(rating_system) <> ''),
    subject_category text CHECK (btrim(subject_category) <> ''),
    confirmed boolean,
    received_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    rating_url text CHECK (btrim(rating_url) <> ''),
    rating_updated_on date
);

-- Принадлежность авторов
CREATE TABLE public.author_affiliations (
    affiliation_id bigserial NOT NULL PRIMARY KEY,
    author_id bigint NOT NULL REFERENCES public.author (author_id) ON DELETE RESTRICT,
    position text CHECK (btrim(position) <> ''),
    valid_from date NOT NULL,
    valid_to date,
    organization_id bigint REFERENCES public.organization (organization_id) ON DELETE RESTRICT,
    department_id bigint REFERENCES public.department (department_id) ON DELETE RESTRICT,
    CHECK (num_nonnulls(organization_id, department_id) = 1),
    CHECK (valid_to IS NULL OR valid_to > valid_from)
);

-- Авторы публикаций
CREATE TABLE public.publication_authors (
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    author_id bigint NOT NULL REFERENCES public.author (author_id) ON DELETE RESTRICT,
    participation_id bigserial NOT NULL PRIMARY KEY,
    author_order integer NOT NULL,
    corresponding boolean,
    credited_name text CHECK (btrim(credited_name) <> ''),
    UNIQUE (publication_id, author_id),
    UNIQUE (publication_id, author_order),
    CHECK (author_order > 0)
);

-- Библиографические описания
CREATE TABLE public.bibliographic_description (
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    bibliographic_description_id bigserial NOT NULL PRIMARY KEY,
    published_on date,
    volume text CHECK (btrim(volume) <> ''),
    issue text CHECK (btrim(issue) <> ''),
    pages text CHECK (btrim(pages) <> ''),
    citation text CHECK (btrim(citation) <> ''),
    language text CHECK (btrim(language) <> ''),
    UNIQUE (publication_id),
    CHECK (published_on BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
);

-- Списки литературы
CREATE TABLE public.bibliography_references (
    reference_id bigserial NOT NULL PRIMARY KEY,
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    position integer NOT NULL,
    citation text NOT NULL CHECK (btrim(citation) <> ''),
    doi text CHECK (btrim(doi) <> ''),
    url text CHECK (btrim(url) <> ''),
    UNIQUE (publication_id, position),
    CHECK (position > 0),
    CHECK (doi = lower(btrim(doi)) AND doi ~ '^10\.[0-9]{4,}/[^[:space:]]+$')
);

-- Заключения ОП и КВЭК
CREATE TABLE public.conclusion (
    conclusion_id bigserial NOT NULL PRIMARY KEY,
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (btrim(kind) <> ''),
    document_number text CHECK (btrim(document_number) <> ''),
    issued_on date,
    source_file text CHECK (btrim(source_file) <> ''),
    confirmed boolean,
    CHECK (kind IN ('OP','KVEK'))
);

-- Значения характеристик
CREATE TABLE public.publication_characteristics (
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    characteristic_id bigint NOT NULL REFERENCES public.characteristic (characteristic_id) ON DELETE RESTRICT,
    value_id bigserial NOT NULL PRIMARY KEY,
    value text NOT NULL,
    UNIQUE (publication_id, characteristic_id)
);

-- Ключевые слова публикаций
CREATE TABLE public.publication_keywords (
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    keyword_id bigint NOT NULL REFERENCES public.keyword (keyword_id) ON DELETE RESTRICT,
    link_id bigserial NOT NULL PRIMARY KEY,
    UNIQUE (publication_id, keyword_id)
);

-- История статусов публикаций
CREATE TABLE public.publication_status (
    status_id bigserial NOT NULL PRIMARY KEY,
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    status_name text NOT NULL CHECK (btrim(status_name) <> ''),
    changed_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    event_order integer NOT NULL,
    UNIQUE (publication_id, event_order),
    CHECK (event_order > 0)
);

-- Полученные записи
CREATE TABLE public.import_record (
    record_id bigserial NOT NULL PRIMARY KEY,
    parser_id bigint NOT NULL REFERENCES public.parser (parser_id) ON DELETE RESTRICT,
    publication_id bigint REFERENCES public.publication (publication_id) ON DELETE SET NULL,
    received_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Рубрики публикаций
CREATE TABLE public.publication_rubrics (
    publication_id bigint NOT NULL REFERENCES public.publication (publication_id) ON DELETE CASCADE,
    rubric_id bigint NOT NULL REFERENCES public.rubric (rubric_id) ON DELETE RESTRICT,
    assignment_id bigserial NOT NULL PRIMARY KEY,
    method text NOT NULL CHECK (btrim(method) <> ''),
    assigned_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    review_state text NOT NULL CHECK (btrim(review_state) <> ''),
    UNIQUE (publication_id, rubric_id)
);

-- Аффилиации в публикациях
CREATE TABLE public.publication_affiliations (
    affiliation_id bigserial NOT NULL PRIMARY KEY,
    organization_id bigint REFERENCES public.organization (organization_id) ON DELETE RESTRICT,
    department_id bigint REFERENCES public.department (department_id) ON DELETE RESTRICT,
    participation_id bigint NOT NULL REFERENCES public.publication_authors (participation_id) ON DELETE CASCADE,
    CHECK (num_nonnulls(organization_id, department_id) = 1)
);


-- Индексы для связей, поиска и отчётов
CREATE INDEX author_education_author_id_idx ON public.author_education (author_id);
CREATE INDEX author_identifiers_author_id_idx ON public.author_identifiers (author_id);
CREATE INDEX author_names_author_id_idx ON public.author_name_variants (author_id);
CREATE INDEX classifier_rubrics_rubric_id_idx ON public.classifier_rubrics (rubric_id);
CREATE INDEX parser_source_id_idx ON public.parser (source_id);
CREATE INDEX publication_project_id_idx ON public.publication (project_id);
CREATE INDEX publication_venue_id_idx ON public.publication (venue_id);
CREATE INDEX venue_identifiers_venue_id_idx ON public.venue_identifiers (venue_id);
CREATE INDEX venue_metrics_venue_id_idx ON public.venue_metrics (venue_id);
CREATE INDEX venue_metrics_source_id_idx ON public.venue_metrics (source_id);
CREATE INDEX author_affiliations_author_id_idx ON public.author_affiliations (author_id);
CREATE INDEX author_affiliations_organization_id_idx ON public.author_affiliations (organization_id);
CREATE INDEX author_affiliations_department_id_idx ON public.author_affiliations (department_id);
CREATE INDEX publication_authors_author_id_idx ON public.publication_authors (author_id);
CREATE INDEX conclusion_publication_id_idx ON public.conclusion (publication_id);
CREATE INDEX publication_characteristics_characteristic_id_idx ON public.publication_characteristics (characteristic_id);
CREATE INDEX publication_keywords_keyword_id_idx ON public.publication_keywords (keyword_id);
CREATE INDEX import_record_parser_id_idx ON public.import_record (parser_id);
CREATE INDEX import_record_publication_id_idx ON public.import_record (publication_id);
CREATE INDEX publication_rubrics_rubric_id_idx ON public.publication_rubrics (rubric_id);
CREATE INDEX publication_affiliations_participation_id_idx ON public.publication_affiliations (participation_id);
CREATE INDEX publication_affiliations_organization_id_idx ON public.publication_affiliations (organization_id);
CREATE INDEX publication_affiliations_department_id_idx ON public.publication_affiliations (department_id);
CREATE UNIQUE INDEX publication_affiliations_organization_uq ON public.publication_affiliations (participation_id, organization_id) WHERE organization_id IS NOT NULL;
CREATE UNIQUE INDEX publication_affiliations_department_uq ON public.publication_affiliations (participation_id, department_id) WHERE department_id IS NOT NULL;
CREATE UNIQUE INDEX author_affiliations_organization_start_uq ON public.author_affiliations (author_id, organization_id, valid_from) WHERE organization_id IS NOT NULL;
CREATE UNIQUE INDEX author_affiliations_department_start_uq ON public.author_affiliations (author_id, department_id, valid_from) WHERE department_id IS NOT NULL;
CREATE UNIQUE INDEX characteristic_name_uq ON public.characteristic (lower(btrim(name)));
CREATE UNIQUE INDEX keyword_without_language_uq ON public.keyword (search_form) WHERE language IS NULL;
CREATE INDEX publication_year_idx ON public.publication (publication_year DESC, publication_id);
CREATE INDEX publication_status_latest_idx ON public.publication_status (publication_id, changed_at DESC, event_order DESC);
CREATE INDEX venue_metrics_latest_idx ON public.venue_metrics (venue_id, rating_system, kind, received_at DESC, metric_id DESC);
CREATE INDEX author_education_period_idx ON public.author_education (author_id, valid_from, valid_to);
CREATE INDEX author_affiliations_period_idx ON public.author_affiliations (author_id, valid_from, valid_to);

-- Нормализация DOI и проверки при сохранении

CREATE FUNCTION public.normalize_doi(p_value text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT nullif(lower(regexp_replace(btrim(p_value),
        '^(https?://(dx\.)?doi\.org/|doi:[[:space:]]*)', '', 'i')), '');
$$;

CREATE FUNCTION public.normalize_doi_trigger() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    NEW.doi := public.normalize_doi(NEW.doi);
    RETURN NEW;
END;
$$;
CREATE TRIGGER publication_doi_normalize BEFORE INSERT OR UPDATE OF doi ON public.publication
FOR EACH ROW EXECUTE FUNCTION public.normalize_doi_trigger();
CREATE TRIGGER reference_doi_normalize BEFORE INSERT OR UPDATE OF doi ON public.bibliography_references
FOR EACH ROW EXECUTE FUNCTION public.normalize_doi_trigger();

CREATE FUNCTION public.is_characteristic_value(p_value text, p_kind text) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE AS $$
BEGIN
    IF p_value IS NULL THEN RETURN false; END IF;
    CASE p_kind
    WHEN 'text' THEN RETURN true;
    WHEN 'integer' THEN
        IF p_value !~ '^[+-]?[0-9]+$' THEN RETURN false; END IF;
        PERFORM p_value::bigint; RETURN true;
    WHEN 'numeric' THEN
        IF p_value !~ '^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+)?$' THEN RETURN false; END IF;
        PERFORM p_value::numeric; RETURN true;
    WHEN 'boolean' THEN RETURN p_value IN ('true','false');
    WHEN 'date' THEN
        IF p_value !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RETURN false; END IF;
        PERFORM p_value::date; RETURN true;
    ELSE RETURN false;
    END CASE;
EXCEPTION WHEN invalid_text_representation OR numeric_value_out_of_range OR datetime_field_overflow OR invalid_datetime_format THEN
    RETURN false;
END;
$$;

CREATE FUNCTION public.validate_characteristic_value() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE v_kind text;
BEGIN
    SELECT c.value_type INTO v_kind FROM public.characteristic c
    WHERE c.characteristic_id = NEW.characteristic_id FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Неизвестная характеристика %', NEW.characteristic_id USING ERRCODE='23503';
    END IF;
    IF NOT public.is_characteristic_value(NEW.value, v_kind) THEN
        RAISE EXCEPTION 'Значение не соответствует типу % характеристики %', v_kind, NEW.characteristic_id
            USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER publication_characteristic_check BEFORE INSERT OR UPDATE ON public.publication_characteristics
FOR EACH ROW EXECUTE FUNCTION public.validate_characteristic_value();

CREATE FUNCTION public.protect_characteristic_type() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    IF NEW.value_type IS DISTINCT FROM OLD.value_type AND EXISTS (
        SELECT 1 FROM public.publication_characteristics v WHERE v.characteristic_id = OLD.characteristic_id
    ) THEN
        RAISE EXCEPTION 'Сначала мигрируйте существующие значения характеристики %', OLD.characteristic_id USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER characteristic_type_check BEFORE UPDATE OF value_type ON public.characteristic
FOR EACH ROW EXECUTE FUNCTION public.protect_characteristic_type();

CREATE FUNCTION public.check_bibliography_year() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE v_year smallint;
BEGIN
    SELECT p.publication_year INTO v_year FROM public.publication p WHERE p.publication_id = NEW.publication_id FOR UPDATE;
    IF NEW.published_on IS NOT NULL AND v_year IS NOT NULL
       AND extract(year FROM NEW.published_on)::integer <> v_year THEN
        RAISE EXCEPTION 'Дата публикации не соответствует году публикации %', NEW.publication_id USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER bibliographic_year_check BEFORE INSERT OR UPDATE ON public.bibliographic_description
FOR EACH ROW EXECUTE FUNCTION public.check_bibliography_year();

CREATE FUNCTION public.check_publication_year() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    IF NEW.publication_year IS NOT NULL AND EXISTS (
        SELECT 1 FROM public.bibliographic_description b WHERE b.publication_id=NEW.publication_id
        AND b.published_on IS NOT NULL AND extract(year FROM b.published_on)::integer <> NEW.publication_year
    ) THEN
        RAISE EXCEPTION 'Год публикации % противоречит библиографическому описанию', NEW.publication_id USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER publication_year_check BEFORE UPDATE OF publication_year ON public.publication
FOR EACH ROW EXECUTE FUNCTION public.check_publication_year();

COMMENT ON COLUMN public.author_affiliations.organization_id IS
'Заполнен только для аффилиации всей организации. При department_id организация выводится через department.organization_id.';
COMMENT ON COLUMN public.publication_affiliations.organization_id IS
'Ровно один из organization_id / department_id; organization_id не дублирует организацию подразделения.';
COMMENT ON COLUMN public.author_affiliations.valid_to IS 'Исключающая правая граница периода [valid_from, valid_to). NULL — открытый период.';
COMMENT ON COLUMN public.author_education.valid_to IS 'Исключающая правая граница периода [valid_from, valid_to). NULL — открытый период.';
COMMENT ON COLUMN public.parser.raw_data IS
'Исходный JSON-документ по ER: данные API/парсинга, внешние ID и метаданные запроса; секреты доступа здесь не хранятся.';
COMMENT ON COLUMN public.publication.publication_year IS 'Известный год публикации. NULL означает отсутствие сведений, а не текущий год.';

-- Поиск похожих публикаций и обработка полученных записей

CREATE FUNCTION public.normalize_title(p_value text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT btrim(regexp_replace(lower(coalesce(p_value, '')), '[^[:alnum:]]+', ' ', 'g'));
$$;

CREATE INDEX publication_normalized_title_idx ON public.publication (public.normalize_title(title));

-- Коэффициент Дайса по множествам символьных триграмм, без расширений PostgreSQL.
CREATE FUNCTION public.title_similarity(p_left text, p_right text) RETURNS numeric
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
WITH n AS (
    SELECT '  ' || public.normalize_title(p_left) || ' ' AS a,
           '  ' || public.normalize_title(p_right) || ' ' AS b
), a AS (
    SELECT DISTINCT substr(n.a, i, 3) AS t FROM n, generate_series(1, length(n.a)-2) i
), b AS (
    SELECT DISTINCT substr(n.b, i, 3) AS t FROM n, generate_series(1, length(n.b)-2) i
)
SELECT CASE
    WHEN public.normalize_title(p_left)='' OR public.normalize_title(p_right)='' THEN 0::numeric
    ELSE 2.0 * (SELECT count(*) FROM a JOIN b USING(t))
             / nullif((SELECT count(*) FROM a)+(SELECT count(*) FROM b), 0)
END;
$$;

CREATE FUNCTION public.find_publication_candidates(
    p_doi text, p_title text, p_year smallint DEFAULT NULL,
    p_min_similarity numeric DEFAULT 0.70, p_limit integer DEFAULT 20
) RETURNS TABLE (publication_id bigint, publication_title text, reason text, score numeric)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    IF p_min_similarity IS NULL OR p_min_similarity<0 OR p_min_similarity>1
       OR p_limit IS NULL OR p_limit<1 OR p_limit>1000 THEN
        RAISE EXCEPTION 'Порог: 0..1; число кандидатов: 1..1000' USING ERRCODE='22023';
    END IF;
    RETURN QUERY
    WITH exact_matches AS (
        SELECT p.publication_id, p.title, 'DOI'::text AS why, 1::numeric AS s
        FROM public.publication p WHERE p.doi=public.normalize_doi(p_doi)
    ), title_matches AS (
        SELECT p.publication_id,p.title,'TITLE'::text AS why,public.title_similarity(p.title,p_title) AS s
        FROM public.publication p
        WHERE (p_year IS NULL OR p.publication_year=p_year OR p.publication_year IS NULL)
          AND NOT EXISTS (SELECT 1 FROM exact_matches e WHERE e.publication_id=p.publication_id)
    )
    SELECT q.publication_id,q.title,q.why,q.s FROM (
        SELECT * FROM exact_matches UNION ALL SELECT * FROM title_matches tm WHERE tm.s>=p_min_similarity
    ) q ORDER BY (q.why='DOI') DESC,q.s DESC,q.publication_id LIMIT p_limit;
END;
$$;

CREATE FUNCTION public.link_import_record(p_record_id bigint, p_publication_id bigint) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
DECLARE v_publication bigint;
BEGIN
    IF p_publication_id IS NULL THEN
        RAISE EXCEPTION 'Нужно передать ID публикации' USING ERRCODE='22023';
    END IF;
    SELECT r.publication_id INTO v_publication FROM public.import_record r
    WHERE r.record_id=p_record_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Полученная запись % не найдена',p_record_id USING ERRCODE='P0002'; END IF;
    IF v_publication IS NOT NULL AND v_publication<>p_publication_id THEN
        RAISE EXCEPTION 'Запись % уже сопоставлена с публикацией %',p_record_id,v_publication USING ERRCODE='23514';
    END IF;
    UPDATE public.import_record SET publication_id=p_publication_id WHERE record_id=p_record_id;
END;
$$;

CREATE VIEW public.rubric_tree AS
SELECT r.*, cardinality(string_to_array(r.path, '/')) AS level FROM public.rubric r;

COMMENT ON FUNCTION public.find_publication_candidates(text,text,smallint,numeric,integer) IS
'Поиск кандидатов: точный нормализованный DOI приоритетен, затем текстовое сходство. Объединение публикаций автоматически не выполняется. Год фильтрует только текстовый поиск.';

-- Отчёты по публикациям и авторам

CREATE FUNCTION public.check_report_context(p_organization_id bigint, p_department_id bigint,
    p_student_categories text[] DEFAULT NULL, p_require_students boolean DEFAULT false) RETURNS void
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    IF p_organization_id IS NULL OR NOT EXISTS (SELECT 1 FROM public.organization o WHERE o.organization_id=p_organization_id) THEN
        RAISE EXCEPTION 'Укажите существующий ID внутренней организации' USING ERRCODE='22023';
    END IF;
    IF p_department_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM public.department d WHERE d.department_id=p_department_id AND d.organization_id=p_organization_id
    ) THEN
        RAISE EXCEPTION 'Подразделение не принадлежит выбранной организации' USING ERRCODE='22023';
    END IF;
    IF p_require_students AND (coalesce(cardinality(p_student_categories),0)=0
       OR array_position(p_student_categories,NULL) IS NOT NULL
       OR EXISTS (SELECT 1 FROM unnest(p_student_categories) v WHERE btrim(v)='')) THEN
        RAISE EXCEPTION 'Укажите непустой список категорий обучения, считающихся студенческими' USING ERRCODE='22023';
    END IF;
END;
$$;

CREATE VIEW public.publication_report_data AS
SELECT p.publication_id,p.title,p.project_id,p.doi,p.vak,e.type_code,e.type_name,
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
    SELECT max(pc.value) FILTER (WHERE lower(btrim(c.name))='код вида документа') AS type_code,
           max(pc.value) FILTER (WHERE lower(btrim(c.name))='вид документа') AS type_name,
           max(pc.value) FILTER (WHERE lower(btrim(c.name))='wos') AS wos,
           max(pc.value) FILTER (WHERE lower(btrim(c.name))='scopus') AS scopus,
           max(pc.value) FILTER (WHERE lower(btrim(c.name))='специальность') AS speciality
    FROM public.publication_characteristics pc JOIN public.characteristic c ON c.characteristic_id=pc.characteristic_id
    WHERE pc.publication_id=p.publication_id
) e ON true
LEFT JOIN LATERAL (
    SELECT ps.status_name FROM public.publication_status ps WHERE ps.publication_id=p.publication_id
    ORDER BY ps.changed_at DESC,ps.event_order DESC LIMIT 1
) s ON true;

CREATE FUNCTION public.report_author_data(p_organization_id bigint,p_department_id bigint,p_student_categories text[])
RETURNS TABLE (publication_id bigint,author_id bigint,full_name text,author_order integer,is_internal boolean,is_student boolean)
LANGUAGE sql STABLE SET search_path=pg_catalog,public AS $$
WITH period AS (
    SELECT p.publication_id,b.published_on,
        CASE WHEN b.published_on IS NOT NULL THEN b.published_on
             WHEN p.publication_year IS NOT NULL THEN make_date(p.publication_year,1,1) END AS starts,
        CASE WHEN b.published_on IS NOT NULL THEN b.published_on+1
             WHEN p.publication_year IS NOT NULL THEN make_date(p.publication_year,12,31)+1 END AS ends
    FROM public.publication p LEFT JOIN public.bibliographic_description b ON b.publication_id=p.publication_id
), affiliations AS (
    SELECT ap.publication_id,ap.author_id,coalesce(pa.organization_id,d.organization_id) AS organization_id,pa.department_id
    FROM public.publication_affiliations pa
    JOIN public.publication_authors ap ON ap.participation_id=pa.participation_id
    LEFT JOIN public.department d ON d.department_id=pa.department_id
    UNION ALL
    SELECT ap.publication_id,ap.author_id,coalesce(aa.organization_id,d.organization_id),aa.department_id
    FROM public.publication_authors ap JOIN period pd ON pd.publication_id=ap.publication_id
    JOIN public.author_affiliations aa ON aa.author_id=ap.author_id
    LEFT JOIN public.department d ON d.department_id=aa.department_id
    WHERE NOT EXISTS (SELECT 1 FROM public.publication_affiliations pa
                      WHERE pa.participation_id=ap.participation_id)
      AND pd.starts IS NOT NULL AND aa.valid_from<=pd.starts AND (aa.valid_to IS NULL OR aa.valid_to>=pd.ends)
)
SELECT ap.publication_id,ap.author_id,concat_ws(' ',a.last_name,a.first_name,a.middle_name),ap.author_order,
       CASE WHEN flags.n=0 THEN NULL
            WHEN flags.matches THEN true
            WHEN p_department_id IS NOT NULL AND flags.organization_only THEN NULL
            ELSE false END,
       edu.student
FROM public.publication_authors ap JOIN public.author a ON a.author_id=ap.author_id JOIN period pd ON pd.publication_id=ap.publication_id
LEFT JOIN LATERAL (
    SELECT count(*) AS n,
           bool_or(f.organization_id=p_organization_id AND (p_department_id IS NULL OR f.department_id=p_department_id)) AS matches,
           bool_or(f.organization_id=p_organization_id AND f.department_id IS NULL) AS organization_only
    FROM affiliations f WHERE f.publication_id=ap.publication_id AND f.author_id=ap.author_id
) flags ON true
LEFT JOIN LATERAL (
    SELECT bool_or(ed.category=ANY(p_student_categories)) AS student
    FROM public.author_education ed WHERE ed.author_id=ap.author_id
      AND pd.starts IS NOT NULL AND ed.valid_from<=pd.starts AND (ed.valid_to IS NULL OR ed.valid_to>=pd.ends)
) edu ON true;
$$;

CREATE FUNCTION public.report_author_groups(p_organization_id bigint,p_department_id bigint,p_student_categories text[])
RETURNS TABLE (publication_id bigint,internal_authors text,external_authors text,student_authors text,
    other_internal_authors text,has_internal_student boolean)
LANGUAGE sql STABLE AS $$
    SELECT ad.publication_id,
       string_agg(ad.full_name,', ' ORDER BY ad.author_order) FILTER (WHERE ad.is_internal),
       string_agg(ad.full_name,', ' ORDER BY ad.author_order) FILTER (WHERE ad.is_internal IS FALSE),
       string_agg(ad.full_name,', ' ORDER BY ad.author_order) FILTER (WHERE ad.is_internal AND ad.is_student),
       string_agg(ad.full_name,', ' ORDER BY ad.author_order) FILTER (WHERE ad.is_internal AND ad.is_student IS DISTINCT FROM true),
       coalesce(bool_or(ad.is_internal AND ad.is_student),false)
    FROM public.report_author_data(p_organization_id,p_department_id,p_student_categories) ad GROUP BY ad.publication_id;
$$;

CREATE FUNCTION public.get_rcni_articles_report(p_internal_organization_id bigint,p_internal_department_id bigint DEFAULT NULL)
RETURNS TABLE (article_title text,journal_name text,doi text,internal_authors text,external_authors text,wos text,scopus text,bibliography text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM public.check_report_context(p_internal_organization_id,p_internal_department_id);
    RETURN QUERY SELECT r.title,r.journal_name,r.doi,n.internal_authors,n.external_authors,r.wos,r.scopus,r.bibliography
    FROM public.publication_report_data r
    LEFT JOIN public.report_author_groups(p_internal_organization_id,p_internal_department_id,NULL) n ON n.publication_id=r.publication_id
    WHERE r.type_code='JOURNAL_ARTICLE' AND r.rcni_level IN ('УБС1','УБС2')
      AND r.publication_year BETWEEN extract(year FROM CURRENT_DATE)::integer-4 AND extract(year FROM CURRENT_DATE)::integer
    ORDER BY r.publication_year DESC,r.publication_id;
END;
$$;

CREATE FUNCTION public.report_student_vak_articles(p_internal_organization_id bigint,p_student_categories text[],p_internal_department_id bigint DEFAULT NULL)
RETURNS TABLE (article_title text,student_authors text,internal_authors text,journal_name text,speciality text,rcni_level text,bibliography text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM public.check_report_context(p_internal_organization_id,p_internal_department_id,p_student_categories,true);
    RETURN QUERY SELECT r.title,n.student_authors,n.other_internal_authors,r.journal_name,r.speciality,r.rcni_level,r.bibliography
    FROM public.publication_report_data r
    JOIN public.report_author_groups(p_internal_organization_id,p_internal_department_id,p_student_categories) n ON n.publication_id=r.publication_id
    WHERE n.has_internal_student AND (
        lower(btrim(r.vak)) NOT IN ('нет','false','0','') OR r.rcni_level IN ('УБС1','УБС2','УБС3','УБС4'))
    ORDER BY r.publication_year DESC NULLS LAST,r.publication_id;
END;
$$;

CREATE FUNCTION public.report_student_articles(p_internal_organization_id bigint,p_student_categories text[],p_internal_department_id bigint DEFAULT NULL)
RETURNS TABLE (article_title text,publication_type text,student_authors text,all_authors text,bibliography text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM public.check_report_context(p_internal_organization_id,p_internal_department_id,p_student_categories,true);
    RETURN QUERY SELECT r.title,r.type_name,n.student_authors,n.internal_authors,r.bibliography
    FROM public.publication_report_data r
    JOIN public.report_author_groups(p_internal_organization_id,p_internal_department_id,p_student_categories) n ON n.publication_id=r.publication_id
    WHERE n.has_internal_student ORDER BY r.publication_year DESC NULLS LAST,r.publication_id;
END;
$$;

CREATE FUNCTION public.report_project_publications()
RETURNS TABLE (project_name text,article_title text,publication_type text,rcni text,publication_year integer,current_status text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    RETURN QUERY SELECT pr.name,r.title,r.type_name,r.rcni_level,r.publication_year,r.current_status
    FROM public.publication_report_data r JOIN public.project pr ON pr.project_id=r.project_id
    ORDER BY CASE r.rcni_level WHEN 'УБС1' THEN 1 WHEN 'УБС2' THEN 2 WHEN 'УБС3' THEN 3 WHEN 'УБС4' THEN 4 ELSE 5 END,
        r.publication_year DESC NULLS LAST,pr.project_id,r.publication_id;
END;
$$;

CREATE FUNCTION public.report_author_wos_scopus(p_author_id bigint,p_internal_organization_id bigint,p_internal_department_id bigint DEFAULT NULL)
RETURNS TABLE (article_title text,publication_year integer,wos text,scopus text)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM public.check_report_context(p_internal_organization_id,p_internal_department_id);
    RETURN QUERY SELECT r.title,r.publication_year,r.wos,r.scopus FROM public.publication_report_data r
    WHERE (lower(btrim(r.wos)) NOT IN ('нет','false','0','') OR lower(btrim(r.scopus)) NOT IN ('нет','false','0',''))
      AND EXISTS (SELECT 1 FROM public.report_author_data(p_internal_organization_id,p_internal_department_id,NULL) ad
                  WHERE ad.publication_id=r.publication_id AND ad.author_id=p_author_id AND ad.is_internal)
    ORDER BY r.publication_year DESC NULLS LAST,r.publication_id;
END;
$$;

COMMIT;
