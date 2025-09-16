import logging

loggers = {}


def configure_logger(name: str, log_level: int = logging.INFO) -> logging.Logger:
    if name in loggers:
        return loggers[name]

    logger = logging.getLogger(name)
    logger.setLevel(log_level)

    if not any(isinstance(handler, logging.StreamHandler) for handler in logger.handlers):
        s_handler = logging.StreamHandler()
        s_handler.setLevel(log_level)
        formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        s_handler.setFormatter(formatter)
        logger.addHandler(s_handler)

    loggers[name] = logger
    return logger
