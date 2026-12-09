# Pretraining and task adaptation

This short source is bundled with Tarsim for the P01 figure demo.

Broad pretraining learns reusable patterns from diverse data and produces one shared checkpoint that can serve as the starting point for several target tasks.

Frozen features keep the pretrained representations fixed and train a task-specific predictor on those features.

Parameter adaptation updates all or selected pretrained parameters for the target task.

Task context supplies instructions or examples for the target task while keeping the model weights fixed.
