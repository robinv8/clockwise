get_filename_component(firmware "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
file(TO_CMAKE_PATH "$ENV{CLOCKWISE_IDF_LIBRARIES}" libraries)
file(TO_CMAKE_PATH "$ENV{CLOCKWISE_CANVAS_DIR}" canvas)
file(TO_CMAKE_PATH "$ENV{CLOCKWISE_IDF_VOICE_INPUTS}" voice_inputs)
if(NOT IS_DIRECTORY "${libraries}" OR NOT EXISTS "${canvas}/Clockface.cpp"
   OR NOT EXISTS "${voice_inputs}/CWVoiceCloudConfig.h" OR NOT EXISTS "${voice_inputs}/srmodels.bin")
    message(FATAL_ERROR "Set CLOCKWISE_IDF_LIBRARIES, CLOCKWISE_CANVAS_DIR and CLOCKWISE_IDF_VOICE_INPUTS for the S3 cloud build.")
endif()

set(matrix "${libraries}/Matrix/src")
set(extra_dirs
    "${libraries}/BusIO"
    "${libraries}/AdafruitGFX"
    "${libraries}/ezTime/src"
    "${libraries}/Improv/src"
    "${libraries}/PNGdec/src"
    "${libraries}/WiFiManager"
)
set(extra_sources)
foreach(path IN LISTS extra_dirs)
    file(GLOB sources "${path}/*.cpp" "${path}/*.c")
    list(APPEND extra_sources ${sources})
endforeach()

idf_component_register(
    SRCS "${firmware}/src/main.cpp"
         "${firmware}/lib/cw-commons/CWDateTime.cpp"
         "${firmware}/lib/cw-gfx-engine/Locator.cpp"
         "${firmware}/lib/cw-gfx-engine/EventBus.cpp"
         "${firmware}/lib/cw-gfx-engine/Sprite.cpp"
         "${canvas}/Clockface.cpp" "${canvas}/CustomSprite.cpp"
         "${matrix}/ESP32-HUB75-MatrixPanel-I2S-DMA.cpp"
         "${matrix}/ESP32-HUB75-MatrixPanel-leddrivers.cpp"
         "${matrix}/platforms/esp32s3/gdma_lcd_parallel16.cpp"
         ${extra_sources}
    INCLUDE_DIRS "${firmware}/src" "${firmware}/lib/cw-commons" "${firmware}/lib/cw-gfx-engine"
                 "${canvas}" "${matrix}" "${libraries}/ArduinoJson/src" "${voice_inputs}" ${extra_dirs}
    PRIV_REQUIRES espressif__arduino-esp32 espressif__esp-sr espressif__esp_codec_dev
                  espressif__esp_websocket_client esp_driver_i2s esp_driver_i2c esp_lcd spiffs mbedtls
)
set_source_files_properties("${canvas}/Clockface.cpp" PROPERTIES COMPILE_OPTIONS -Wno-error=parentheses)
set_source_files_properties("${libraries}/ezTime/src/ezTime.cpp" PROPERTIES COMPILE_OPTIONS -Wno-error=int-in-bool-context)
set_source_files_properties("${libraries}/WiFiManager/WiFiManager.cpp" PROPERTIES COMPILE_OPTIONS -Wno-error=format)
target_compile_definitions(${COMPONENT_LIB} PRIVATE
    CW_FW_VERSION="${PROJECT_VER}" CW_FW_NAME="CanvasFactoryWake" CW_S3_PROTOTYPE CW_CLOUD_VOICE
    CW_FACTORY_WAKE CW_VOICE_DIRECT_CAPTURE CW_WIFI_DIAGNOSTICS BOARD_HAS_PSRAM
)
target_add_binary_data(${COMPONENT_LIB} "${voice_inputs}/srmodels.bin" BINARY)
