from yuxi.video.talking import talking_narration_limit, talking_script_limit


def test_talking_limits_are_stable():
    assert talking_narration_limit(15) == 120
    assert talking_narration_limit(15, own_voice=True) == 52
    assert talking_script_limit(15, 3) == 1800


def test_mp_auto_prepare_uses_own_voice_narration_rules():
    import inspect

    from yuxi.video.talking import prepare_talking_job

    source = inspect.getsource(prepare_talking_job)
    assert '"use_own_voice": bool(request.get("use_own_voice"))' in source
    assert talking_narration_limit(25, own_voice=True) == 92


def test_create_talking_job_auto_is_exported():
    from yuxi.video import talking

    assert callable(talking.create_talking_job_auto)
    assert callable(talking.prepare_talking_job)
    assert callable(talking._duration_seconds)


def test_worker_registers_talking_prepare():
    from yuxi.services.run_worker import WorkerSettings
    from yuxi.video.worker import process_talking_prepare

    assert process_talking_prepare in WorkerSettings.functions
