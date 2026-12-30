output "server_id" {
  value = hcloud_server.brain.id
}

output "firewall_id" {
  value = hcloud_firewall.brain.id
}

output "ipv4" {
  value = hcloud_server.brain.ipv4_address
}

output "ipv6_network" {
  value = hcloud_server.brain.ipv6_network
}
