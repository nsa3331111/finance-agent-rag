output "url" {
  description = "Open this for the UI and API."
  value       = "${local.https ? "https" : "http"}://${aws_lb.main.dns_name}"
}

output "ecr_repository_url" {
  description = "Push the image here, tagged with var.image_tag."
  value       = aws_ecr_repository.app.repository_url
}

output "cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "service_name" {
  value = aws_ecs_service.app.name
}

output "log_group" {
  description = "App logs (see docs/runbook.md)."
  value       = aws_cloudwatch_log_group.app.name
}
