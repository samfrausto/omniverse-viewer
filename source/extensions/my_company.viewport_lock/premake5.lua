local ext = get_current_extension_info()

project_ext(ext)

repo_build.prebuild_link {
    { "my_company", ext.target_dir.."/my_company" },
}
