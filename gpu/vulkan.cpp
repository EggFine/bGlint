#include "ellipse.hpp"
#include <bglint/vulkan.hpp>
#include <chrono>
#include <cstring>
#include <utility>
#include <vulkan/vulkan.h>
namespace bglint {
namespace {
#include "bake_spv.inc"
void check(VkResult result) {
    if (result != VK_SUCCESS)
        throw std::runtime_error("Vulkan operation failed (" + std::to_string(result) + ")");
}
constexpr unsigned capacity = 262144;
struct Config {
    std::uint32_t mode, width, cols, rows, count;
};
struct Result {
    Texel material, mean;
};
static_assert(sizeof(Texel) == 16 && sizeof(Result) == 32 && sizeof(Config) == 20);
struct Storage {
    VkBuffer buffer{};
    VkDeviceMemory memory{};
    void* mapped{};
};
} // namespace
struct VulkanBaker::Impl {
    VkInstance instance{};
    VkPhysicalDevice physical{};
    VkDevice device{};
    VkQueue queue{};
    VkCommandPool pool{};
    VkCommandBuffer commands{};
    VkDescriptorPool descriptors{};
    VkDescriptorSetLayout bindings{};
    VkDescriptorSet set{};
    VkPipelineLayout layout{};
    VkShaderModule shader{};
    VkPipeline pipeline{};
    ComputeDevice info{};
    Storage input, output;
    VkQueryPool query{};
    unsigned bits = 0;
    double period = 0;
    ComputeStats stats{};

    void allocate(Storage& s, VkDeviceSize bytes) {
        VkBufferCreateInfo ci{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        ci.size = bytes;
        ci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;
        check(vkCreateBuffer(device, &ci, nullptr, &s.buffer));
        VkMemoryRequirements req;
        vkGetBufferMemoryRequirements(device, s.buffer, &req);
        VkPhysicalDeviceMemoryProperties memory;
        vkGetPhysicalDeviceMemoryProperties(physical, &memory);
        const auto flags = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        for (unsigned i = 0; i < memory.memoryTypeCount; ++i) {
            if ((req.memoryTypeBits & (1u << i)) &&
                (memory.memoryTypes[i].propertyFlags & flags) == flags) {
                VkMemoryAllocateInfo alloc{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
                alloc.allocationSize = req.size;
                alloc.memoryTypeIndex = i;
                check(vkAllocateMemory(device, &alloc, nullptr, &s.memory));
                stats.storageBytes += req.size;
                if (memory.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT)
                    stats.deviceLocalBytes += req.size;
                check(vkBindBufferMemory(device, s.buffer, s.memory, 0));
                check(vkMapMemory(device, s.memory, 0, bytes, 0, &s.mapped));
                return;
            }
        }
        throw std::runtime_error("Coherent storage memory unavailable");
    }
    void init(unsigned index) {
        VkInstanceCreateInfo create{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
        check(vkCreateInstance(&create, nullptr, &instance));
        unsigned n = 0;
        check(vkEnumeratePhysicalDevices(instance, &n, nullptr));
        if (!n)
            throw std::runtime_error("No Vulkan devices");
        std::vector<VkPhysicalDevice> devices(n);
        check(vkEnumeratePhysicalDevices(instance, &n, devices.data()));
        unsigned family = 0;
        int ranking = 0;
        for (unsigned i = 0; i < n; ++i) {
            if (index != ~0u && index != i)
                continue;
            VkPhysicalDeviceProperties p;
            vkGetPhysicalDeviceProperties(devices[i], &p);
            const int rank = p.deviceType == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU     ? 4
                             : p.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ? 3
                             : p.deviceType == VK_PHYSICAL_DEVICE_TYPE_CPU            ? 1
                                                                                      : 2;
            if (rank <= ranking)
                continue;
            unsigned count = 0;
            vkGetPhysicalDeviceQueueFamilyProperties(devices[i], &count, nullptr);
            std::vector<VkQueueFamilyProperties> q(count);
            vkGetPhysicalDeviceQueueFamilyProperties(devices[i], &count, q.data());
            for (unsigned j = 0; j < count; ++j)
                if (q[j].queueCount && (q[j].queueFlags & VK_QUEUE_COMPUTE_BIT)) {
                    physical = devices[i];
                    family = j;
                    bits = q[j].timestampValidBits;
                    period = p.limits.timestampPeriod;
                    ranking = rank;
                    std::string name = p.deviceName;
                    info = {name, i, p.vendorID, p.driverVersion,
                            rank == 1 || name.find("SwiftShader") != std::string::npos ||
                                name.find("llvmpipe") != std::string::npos};
                    break;
                }
        }
        if (!physical)
            throw std::runtime_error("No matching Vulkan compute queue");
        const float priority = 1;
        VkDeviceQueueCreateInfo q{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
        q.queueFamilyIndex = family;
        q.queueCount = 1;
        q.pQueuePriorities = &priority;
        VkDeviceCreateInfo d{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO};
        d.queueCreateInfoCount = 1;
        d.pQueueCreateInfos = &q;
        check(vkCreateDevice(physical, &d, nullptr, &device));
        vkGetDeviceQueue(device, family, 0, &queue);
        allocate(input, capacity * 4 * sizeof(Texel));
        allocate(output, capacity * sizeof(Result));
        VkCommandPoolCreateInfo poolInfo{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
        poolInfo.queueFamilyIndex = family;
        check(vkCreateCommandPool(device, &poolInfo, nullptr, &pool));
        VkCommandBufferAllocateInfo cmd{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
        cmd.commandPool = pool;
        cmd.commandBufferCount = 1;
        check(vkAllocateCommandBuffers(device, &cmd, &commands));
        VkDescriptorSetLayoutBinding slots[2]{};
        for (unsigned i = 0; i < 2; ++i)
            slots[i] = {i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT, nullptr};
        VkDescriptorSetLayoutCreateInfo desc{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
        desc.bindingCount = 2;
        desc.pBindings = slots;
        check(vkCreateDescriptorSetLayout(device, &desc, nullptr, &bindings));
        VkDescriptorPoolSize size{VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2};
        VkDescriptorPoolCreateInfo dp{VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO};
        dp.maxSets = 1;
        dp.poolSizeCount = 1;
        dp.pPoolSizes = &size;
        check(vkCreateDescriptorPool(device, &dp, nullptr, &descriptors));
        VkDescriptorSetAllocateInfo da{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO};
        da.descriptorPool = descriptors;
        da.descriptorSetCount = 1;
        da.pSetLayouts = &bindings;
        check(vkAllocateDescriptorSets(device, &da, &set));
        VkDescriptorBufferInfo buffers[] = {{input.buffer, 0, VK_WHOLE_SIZE},
                                            {output.buffer, 0, VK_WHOLE_SIZE}};
        VkWriteDescriptorSet writes[2]{};
        for (unsigned i = 0; i < 2; ++i) {
            writes[i].sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET;
            writes[i].dstSet = set;
            writes[i].dstBinding = i;
            writes[i].descriptorCount = 1;
            writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
            writes[i].pBufferInfo = &buffers[i];
        }
        vkUpdateDescriptorSets(device, 2, writes, 0, nullptr);
        VkPushConstantRange range{VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(Config)};
        VkPipelineLayoutCreateInfo pl{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
        pl.setLayoutCount = 1;
        pl.pSetLayouts = &bindings;
        pl.pushConstantRangeCount = 1;
        pl.pPushConstantRanges = &range;
        check(vkCreatePipelineLayout(device, &pl, nullptr, &layout));
        VkShaderModuleCreateInfo mod{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};
        mod.codeSize = sizeof(code);
        mod.pCode = code;
        check(vkCreateShaderModule(device, &mod, nullptr, &shader));
        VkComputePipelineCreateInfo pipe{VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
        pipe.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
        pipe.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
        pipe.stage.module = shader;
        pipe.stage.pName = "main";
        pipe.layout = layout;
        if (bits && period > 0) {
            VkQueryPoolCreateInfo infoQuery{VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO};
            infoQuery.queryType = VK_QUERY_TYPE_TIMESTAMP;
            infoQuery.queryCount = 2;
            if (vkCreateQueryPool(device, &infoQuery, nullptr, &query) != VK_SUCCESS)
                query = {};
        }
        check(vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &pipe, nullptr, &pipeline));
    }
    void execute(Config config) {
        check(vkResetCommandPool(device, pool, 0));
        VkCommandBufferBeginInfo start{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        start.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
        check(vkBeginCommandBuffer(commands, &start));
        vkCmdBindPipeline(commands, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
        vkCmdBindDescriptorSets(commands, VK_PIPELINE_BIND_POINT_COMPUTE, layout, 0, 1, &set, 0,
                                nullptr);
        vkCmdPushConstants(commands, layout, VK_SHADER_STAGE_COMPUTE_BIT, 0, sizeof(config), &config);
        if (query) {
            vkCmdResetQueryPool(commands, query, 0, 2);
            vkCmdWriteTimestamp(commands, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, query, 0);
        }
        vkCmdDispatch(commands, (config.count + 63) / 64, 1, 1);
        if (query)
            vkCmdWriteTimestamp(commands, VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT, query, 1);
        VkMemoryBarrier barrier{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
        barrier.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
        barrier.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
        vkCmdPipelineBarrier(commands, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                             0, 1, &barrier, 0, nullptr, 0, nullptr);
        check(vkEndCommandBuffer(commands));
        VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        submit.commandBufferCount = 1;
        submit.pCommandBuffers = &commands;
        check(vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE));
        const auto startWait = std::chrono::steady_clock::now();
        check(vkQueueWaitIdle(queue));
        stats.waitMs +=
            std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - startWait)
                .count();
        ++stats.submissions;
        if (query) {
            std::uint64_t ticks[2]{};
            const auto rc = vkGetQueryPoolResults(device, query, 0, 2, sizeof(ticks), ticks,
                                                  sizeof(ticks[0]), VK_QUERY_RESULT_64_BIT);
            const auto interval = (ticks[1] - ticks[0]) & (~std::uint64_t{0} >> (64 - bits));
            if (rc != VK_SUCCESS || !interval)
                stats.timestamps = false;
            else
                stats.dispatchMs += double(interval) * period * 1e-6;
        }
    }
    ~Impl() {
        if (device) {
            vkDeviceWaitIdle(device);
            vkDestroyQueryPool(device, query, nullptr);
            vkDestroyCommandPool(device, pool, nullptr);
            vkDestroyPipeline(device, pipeline, nullptr);
            vkDestroyShaderModule(device, shader, nullptr);
            vkDestroyPipelineLayout(device, layout, nullptr);
            vkDestroyDescriptorPool(device, descriptors, nullptr);
            vkDestroyDescriptorSetLayout(device, bindings, nullptr);
            for (Storage* s : {&input, &output}) {
                if (s->mapped)
                    vkUnmapMemory(device, s->memory);
                vkDestroyBuffer(device, s->buffer, nullptr);
                vkFreeMemory(device, s->memory, nullptr);
            }
            vkDestroyDevice(device, nullptr);
        }
        if (instance)
            vkDestroyInstance(instance, nullptr);
    }
};
VulkanBaker::VulkanBaker(unsigned device) : worker(std::make_unique<Impl>()) {
    worker->init(device);
}
VulkanBaker::~VulkanBaker() = default;
const ComputeDevice& VulkanBaker::device() const noexcept {
    return worker->info;
}
ComputeStats VulkanBaker::statistics() const noexcept {
    return worker->stats;
}
std::vector<Level> VulkanBaker::bake(Level base, ComputeMethod method) {
    unsigned w = base.width, h = base.height;
    if (!std::has_single_bit(w) || !std::has_single_bit(h) || w > 8192 || h > 8192 ||
        base.pixels.size() != std::size_t(w) * h || unsigned(method) > 2)
        throw std::invalid_argument("Vulkan requires valid power-of-two dimensions up to 8192");
    worker->stats.dispatchMs = worker->stats.waitMs = 0;
    worker->stats.submissions = 0;
    worker->stats.timestamps = worker->query != VK_NULL_HANDLE;
    detail::normalizePixels(base);
    std::vector<Level> out;
    out.reserve(std::bit_width(std::max(w, h)));
    out.push_back(std::move(base));
    std::vector<Texel> previous;
    while (w > 1 || h > 1) {
        const unsigned cols = w > 1 ? 2 : 1, rows = h > 1 ? 2 : 1, dw = w / cols, dh = h / rows;
        const auto& source = previous.empty() ? out.front().pixels : previous;
        Level next{dw, dh, std::vector<Texel>(std::size_t(dw) * dh)};
        std::vector<Texel> carry(next.pixels.size());
        for (unsigned y = 0; y < dh;) {
            unsigned strip = std::min(dh - y, capacity / dw), count = dw * strip;
            std::memcpy(worker->input.mapped, source.data() + std::size_t(y) * rows * w,
                        count * cols * rows * sizeof(Texel));
            worker->execute({unsigned(method), w, cols, rows, count});
            auto* buffer = static_cast<const Result*>(worker->output.mapped);
            for (unsigned i = 0; i < count; ++i) {
                next.pixels[y * dw + i] = buffer[i].material;
                carry[y * dw + i] = buffer[i].mean;
            }
            y += strip;
        }
        out.push_back(std::move(next));
        previous = std::move(carry);
        w = dw;
        h = dh;
    }
    return out;
}
std::vector<float> VulkanBaker::shade(std::span<const LightingProbe> probes) {
    std::vector<float> values;
    values.reserve(probes.size());
    for (std::size_t start = 0; start < probes.size(); start += capacity) {
        const auto count = unsigned(std::min<std::size_t>(capacity, probes.size() - start));
        auto* target = static_cast<Texel*>(worker->input.mapped);
        for (unsigned i = 0; i < count; ++i) {
            const auto& p = probes[start + i];
            for (const auto& v : {p.material.material, p.material.stretch})
                *target++ = {v[0] / 255.f, v[1] / 255.f, v[2] / 255.f, v[3] / 255.f};
            *target++ = detail::texel(detail::directionOf(p.view), 0);
            *target++ = detail::texel(detail::directionOf(p.light), 0);
        }
        worker->execute({3, 0, 0, 0, count});
        auto* buffer = static_cast<const Result*>(worker->output.mapped);
        for (unsigned i = 0; i < count; ++i)
            values.push_back(buffer[i].material.x);
    }
    return values;
}
} // namespace bglint
