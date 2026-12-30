mock_provider "hcloud" {
  mock_resource "hcloud_server" {
    defaults = { id = "13" }
  }
  mock_resource "hcloud_firewall" {
    defaults = { id = "11" }
  }
  mock_resource "hcloud_ssh_key" {
    defaults = { id = "12" }
  }
}

variables {
  run_id               = "test-01"
  server_type          = "cpx42"
  location             = "hel1"
  owner_ssh_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIO5+LPS4Xj7gM3NmdCnN8F6drsTBHnV+IMyKLc1f1nHq"
  user_data            = "#cloud-config\n{}\n"
}

run "fresh" {
  command = apply

  assert {
    condition = (
      length(terraform_data.setup) == 0 &&
      hcloud_server.brain.firewall_ids == toset([tonumber(hcloud_firewall.brain.id)]) &&
      toset(hcloud_server.brain.ssh_keys) == toset([hcloud_ssh_key.brain.id]) &&
      length(hcloud_firewall.brain.rule) == 0 &&
      hcloud_server.brain.iso == null &&
      hcloud_server.brain.image == "debian-13"
    )
    error_message = "Create the Debian server with the empty firewall and owner SSH key."
  }
}

run "unchanged" {
  command = plan

  assert {
    condition     = output.server_id == run.fresh.server_id
    error_message = "An unchanged second plan must retain the original server."
  }
}

run "reject_multibyte_seed_over_limit" {
  command = plan
  variables {
    user_data = join("", [for i in range(513) : "éééééééééééééééééééééééééééééééé"])
  }
  expect_failures = [var.user_data]
}

run "server_after_create" {
  command = plan
  variables {
    setup_server = true
  }
  assert {
    condition = (
      length(terraform_data.setup) == 1 &&
      terraform_data.setup[0].input.run_id == var.run_id &&
      terraform_data.setup[0].input.ids["hcloud_server.brain"] == tonumber(hcloud_server.brain.id) &&
      terraform_data.setup[0].input.ids["hcloud_firewall.brain"] == tonumber(hcloud_firewall.brain.id) &&
      terraform_data.setup[0].input.ids["hcloud_ssh_key.brain"] == tonumber(hcloud_ssh_key.brain.id)
    )
    error_message = "Wait for server verification with the three independently checked Hetzner IDs for this run."
  }
}
