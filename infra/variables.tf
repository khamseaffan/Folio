variable "project_id" {
  type    = string
  default = "khamsebot"
}

variable "region" {
  type    = string
  default = "us-central1"
}

# Which catalog model each tier uses, as provider:model_id, for example anthropic:claude-sonnet-5-5.
# An empty value keeps the tier's default (OpenAI). The provider's API key is already wired in.
variable "model_strong" {
  type    = string
  default = ""
  validation {
    condition     = var.model_strong == "" || can(regex("^(openai|anthropic|xai):.+$", var.model_strong))
    error_message = "model_strong is empty or provider:model_id with the provider openai, anthropic or xai."
  }
}

variable "model_standard" {
  type    = string
  default = ""
  validation {
    condition     = var.model_standard == "" || can(regex("^(openai|anthropic|xai):.+$", var.model_standard))
    error_message = "model_standard is empty or provider:model_id with the provider openai, anthropic or xai."
  }
}

variable "model_light" {
  type    = string
  default = ""
  validation {
    condition     = var.model_light == "" || can(regex("^(openai|anthropic|xai):.+$", var.model_light))
    error_message = "model_light is empty or provider:model_id with the provider openai, anthropic or xai."
  }
}

variable "frontend_origin" {
  type    = string
  default = "https://folio.khamseaffan.com"
}

# The Google Drive pieces below are public values. The client secret is a Secret Manager secret.
variable "drive_client_id" {
  type    = string
  default = ""
}

variable "drive_picker_api_key" {
  type    = string
  default = ""
}

variable "drive_app_id" {
  type    = string
  default = ""
}

variable "github_repo" {
  type    = string
  default = "khamseaffan/Folio"
}

# Placeholder until the first real image is pushed. Deploys change the image outside Terraform.
variable "api_image" {
  type    = string
  default = "us-docker.pkg.dev/cloudrun/container/hello"
}

# Same placeholder idea as api_image, for the image that has Chrome.
variable "research_image" {
  type    = string
  default = "us-docker.pkg.dev/cloudrun/container/hello"
}
