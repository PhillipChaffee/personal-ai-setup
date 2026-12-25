terraform {
  required_version = "= 1.16.2"
  required_providers {
    hcloud = {
      source  = "hetznercloud/hcloud"
      version = "= 1.72.0"
    }
  }
}

variable "run_id" {
  type = string
  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,46}[a-z0-9]$|^[a-z0-9]$", var.run_id))
    error_message = "Choose a run ID of 1–48 lowercase letters, digits or interior hyphens."
  }
}

variable "server_type" {
  type = string
  validation {
    condition     = var.server_type == "cpx42"
    error_message = "This boot profile requires cpx42."
  }
}

variable "location" {
  type = string
  validation {
    condition     = var.location == "hel1"
    error_message = "This boot profile requires hel1."
  }
}

variable "owner_ssh_public_key" {
  type = string
  validation {
    condition     = can(regex("^ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}$", var.owner_ssh_public_key))
    error_message = "Supply the owner's Ed25519 public key, without a comment."
  }
}

variable "user_data" {
  type = string
  validation {
    condition     = length(var.user_data) > 0 && floor(length(replace(base64encode(var.user_data), "/=+$/", "")) * 6 / 8) <= 32768
    error_message = "Public user data must fit in 32,768 UTF-8 bytes."
  }
}

locals {
  name   = "brain-${var.run_id}"
  labels = { brain-run = var.run_id }
}

resource "hcloud_firewall" "brain" {
  name   = local.name
  labels = local.labels

  # The server owns its initial attachment. The runner checks all live targets.
  lifecycle {
    ignore_changes = [apply_to]
  }
}

resource "hcloud_ssh_key" "brain" {
  name       = local.name
  labels     = local.labels
  public_key = var.owner_ssh_public_key
}

resource "hcloud_server" "brain" {
  name         = local.name
  labels       = local.labels
  image        = "debian-13"
  location     = var.location
  server_type  = var.server_type
  firewall_ids = [hcloud_firewall.brain.id]
  ssh_keys     = [hcloud_ssh_key.brain.id]
  user_data    = var.user_data
  backups      = false

  # The API omits both write-only create inputs on import. The lifecycle runner
  # verifies their immutable digest in the run ledger before every operation.
  lifecycle {
    ignore_changes = [ssh_keys, user_data]
  }
}
