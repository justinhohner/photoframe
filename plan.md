## Background

This Python Django 4.0 project to display and manage access to images. Access to various sites and the images hosted on those sites is be managed through a web interface. Images are displayed in a kiosk like mode that selects images based on user preferences for a user specified duration.

## Goals
- [x] Create admin interface to connect to various sites, specifically google drive
- [x] Connect to google drive to read and display images
  - [x] allow use to select folder to iterate through images, including subfolders
  - [x] storage images locally for quicker changes between Images
- [x] Display images
  - [x] adjust images to fit the display dimensions
  - [x] rotate images for display orientation
  - [x] image display should run in a kiosk like mode with no user interaction

## Scratch Space

## Agent Scratch Space

- Security work: branch `codex/security-hardening`, issues #1–#4 first.
- [x] Review repository and create issues #1–#10.
- [x] #1 Write failing access-control/CSRF tests, restrict management endpoints, verify.
- [x] #2 Write failing path/token tests, confine downloads and replace pickle, verify.
- [ ] #3 Test and harden settings, startup, and administrator provisioning.
- [x] #4 Upgrade supported dependencies, audit, and verify regressions.
- [ ] Run coverage and deployment checks; review and commit changes.
- Deferred: Ansible (#9), performance (#10), maintainability follow-ups (#5–#8).
