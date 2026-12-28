variable "aws_region" {
  description = "Région AWS principale (Canada Central)"
  type        = string
  default     = "ca-central-1"
}

variable "project_name" {
  description = "Préfixe des ressources IAM et Budget"
  type        = string
  default     = "assistant-reglements-longueuil"
}

variable "trusted_principal_arn" {
  description = "ARN du principal AWS autorisé à assumer le rôle Bedrock (ex. votre utilisateur/rôle SSO)"
  type        = string
  default     = "arn:aws:iam::123456789012:root"
}

variable "bedrock_embedding_model_id" {
  description = "Identifiant du modèle d'embeddings Amazon Titan V2"
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "bedrock_llm_inference_profile_id" {
  description = "Identifiant du profil d'inférence Claude Haiku dans ca-central-1"
  type        = string
  default     = "ca.anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "budget_limit_usd" {
  description = "Plafond mensuel de l'alerte AWS Budgets (en USD)"
  type        = string
  default     = "5"
}

variable "alert_email" {
  description = "Adresse courriel recevant les alertes de budget AWS"
  type        = string
  default     = "remplacer@example.com"
}
