variable "region" {
  description = "Région AWS."
  type        = string
  default     = "eu-north-1"
}

variable "budget_email" {
  description = "Adresse qui reçoit l'alerte de budget. Valeur locale, hors dépôt (terraform.tfvars)."
  type        = string
  sensitive   = true
}

variable "budget_limit_usd" {
  description = "Plafond mensuel en dollars."
  type        = number
  default     = 20
}

# Configuration de la route du coach. Valeurs locales, hors dépôt (terraform.tfvars).
# Elles finissent dans l'état Terraform (S3 chiffré) et dans les variables de la fonction.
variable "supabase_url" {
  description = "URL du projet Supabase de test (ova-test). Jamais la production."
  type        = string
}

variable "supabase_anon_key" {
  description = "Clé anon du projet Supabase de test."
  type        = string
  sensitive   = true
}

variable "anthropic_api_key" {
  description = "Clé de l'API Anthropic."
  type        = string
  sensitive   = true
}

variable "coach_allowed_users" {
  description = "Identifiants Supabase autorisés, séparés par des virgules. Comptes de test seulement."
  type        = string
}

variable "coach_max_cost_usd" {
  description = "Plafond de coût par question, en dollars."
  type        = number
  default     = 0.05
}
