from django.db import migrations


class Migration(migrations.Migration):
	dependencies = [("registry", "0001_initial")]
	operations = [
		migrations.RunSQL(
			(
				"\n"
				"        ALTER TABLE app.registry_profile ADD CONSTRAINT profile_author_fk FOREIGN "
				"KEY(author_id) REFERENCES public.author(author_id) ON DELETE RESTRICT;\n"
				"        ALTER TABLE app.registry_profile ADD CONSTRAINT profile_role_check "
				"CHECK(role IN ('admin','author','reader'));\n"
				"        ALTER TABLE app.registry_ownership ADD CONSTRAINT "
				"ownership_publication_fk FOREIGN KEY(publication_id) REFERENCES "
				"public.publication(publication_id) ON DELETE CASCADE;\n"
				"    "
			),
			reverse_sql=(
				"ALTER TABLE app.registry_profile DROP CONSTRAINT profile_author_fk; ALTER TABLE "
				"app.registry_profile DROP CONSTRAINT profile_role_check; ALTER TABLE "
				"app.registry_ownership DROP CONSTRAINT ownership_publication_fk;"
			),
		)
	]
