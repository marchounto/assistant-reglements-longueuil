data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "assume_role" {
  statement {
    sid     = "AllowTrustedPrincipalAssume"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = [var.trusted_principal_arn]
    }
  }
}

resource "aws_iam_role" "bedrock_demo" {
  name               = "${var.project_name}-bedrock-role"
  assume_role_policy = data.aws_iam_policy_document.assume_role.json
  description        = "Rôle minimal limité exclusivement aux deux modèles Bedrock utilisés par la démo"
}

# Principe du moindre privilège : accès uniquement aux 2 modèles retenus (pas de bedrock:*)
data "aws_iam_policy_document" "bedrock_least_privilege" {
  statement {
    sid    = "AllowInvokeSelectedBedrockModels"
    effect = "Allow"
    actions = [
      "bedrock:InvokeModel",
      "bedrock:InvokeModelWithResponseStream",
    ]
    resources = [
      "arn:aws:bedrock:${var.aws_region}::foundation-model/${var.bedrock_embedding_model_id}",
      "arn:aws:bedrock:${var.aws_region}:${data.aws_caller_identity.current.account_id}:inference-profile/${var.bedrock_llm_inference_profile_id}",
      "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-*",
    ]
  }
}

resource "aws_iam_role_policy" "bedrock_least_privilege" {
  name   = "${var.project_name}-bedrock-invoke-only"
  role   = aws_iam_role.bedrock_demo.id
  policy = data.aws_iam_policy_document.bedrock_least_privilege.json
}

output "bedrock_role_arn" {
  description = "ARN du rôle IAM à utiliser pour exécuter la démo avec PROVIDER=bedrock"
  value       = aws_iam_role.bedrock_demo.arn
}
