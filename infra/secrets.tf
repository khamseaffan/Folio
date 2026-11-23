resource "google_secret_manager_secret" "database_url" {
  secret_id = "database-url"

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled]
}

resource "google_secret_manager_secret_version" "database_url" {
  secret      = google_secret_manager_secret.database_url.id
  secret_data = "postgresql://folio:${random_password.database.result}@${google_sql_database_instance.folio.private_ip_address}:5432/folio?sslmode=require"
}

# The value is added by hand: gcloud secrets versions add openai-api-key
resource "google_secret_manager_secret" "openai_api_key" {
  secret_id = "openai-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled]
}

# The value is added by hand: gcloud secrets versions add anthropic-api-key
resource "google_secret_manager_secret" "anthropic_api_key" {
  secret_id = "anthropic-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled]
}

# The value is added by hand: gcloud secrets versions add grok-ai-api-key
resource "google_secret_manager_secret" "grok_ai_api_key" {
  secret_id = "grok-ai-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled]
}

# The value is added by hand: gcloud secrets versions add tavily-api-key
resource "google_secret_manager_secret" "tavily_api_key" {
  secret_id = "tavily-api-key"

  replication {
    auto {}
  }

  depends_on = [google_project_service.enabled]
}
