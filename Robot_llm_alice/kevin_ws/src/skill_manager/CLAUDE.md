# skill_manager

This directory is a ROS2 package.

## Overview

Add a description of what this package does here.

## Structure

- `setup.py` - Package setup and installation configuration
- `skill_manager/` - Main package directory


## Usage

Add usage instructions here.

## Development

Add development setup and contribution guidelines here.

## Message Type
{
  "ID": "",
  "skills": [
    {
      "skill_id": 1,
      "params": {
        "target": "$item_area"
      }
    },
    {
      "skill_id": 2,
      "params": {
        "entity": "杯子",
        "object_height": 0.12,
        "vlm_config": {
          "prompt_template": "locate_for_grasp",
          "entity": "杯子",
          "confidence_threshold": 0.85,
          "max_attempts": 3,
          "timeout": 5.0
        },
        "successor_context": "grasp"
      }
    },
    {
      "skill_id": 3,
      "params": {
        "object_policy": "cup_grasp_v1"
      }
    },
    {
      "skill_id": 1,
      "params": {
        "target": [
          10.5,
          8.2
        ]
      }
    },
    {
      "skill_id": 4,
      "params": {
        "template_id": "1"
      }
    },
    {
      "skill_id": 2,
      "params": {
        "entity": "桌面空白区域",
        "vlm_config": {
          "prompt_template": "locate_for_release",
          "entity": "桌面空白区域",
          "confidence_threshold": 0.8,
          "max_attempts": 2,
          "timeout": 3.0
        },
        "successor_context": "release",
        "object_height": 0.1
      }
    },
    {
      "skill_id": 5,
      "params": {}
    }
  ]
}